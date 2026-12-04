"""
Tune and evaluate CVSyncAI's scoring on the public resume/job-description fit dataset.

Dataset: cnamuangtoun/resume-job-description-fit on Hugging Face
(8,000 resume/JD pairs labeled "No Fit" / "Potential Fit" / "Good Fit",
pre-split into train and test with disjoint job descriptions).

Protocol:
1. Skill score for every pair from the production matcher (model independent).
2. Semantic score for every pair under each candidate embedding model, using
   the production semantic scoring (same texts, same component weights).
3. On the train split only: pick the blend weight (SKILL_SCORE_WEIGHT) per
   model, then pick the model with the best tuned train NDCG.
4. Report on the held-out test split: for each job description, rank its
   labeled candidate resumes and compute NDCG@10 (Good=2, Potential=1, No=0),
   plus ROC-AUC for separating any-fit from no-fit.

Usage:
    python -m benchmarks.fit_benchmark
    python -m benchmarks.fit_benchmark --models all-MiniLM-L6-v2 BAAI/bge-small-en-v1.5
Scores are cached per model in data/external/, so reruns only redo the evaluation.

LLM requirement-level scorer (needs an LLM API key; costs money):
    python -m benchmarks.fit_benchmark --scorer requirements --limit-jds 20 --train-sample 200
    --limit-jds N      evaluate on the first N test JDs (sorted), default all
    --train-sample N   tune a blend alpha*requirements + (1-alpha)*semantic on N train pairs
    --workers N        parallel LLM calls (default 8)
    --yes              skip the cost confirmation
Per-pair scores are cached in data/external/fit_{split}_requirements.csv and reruns resume.
"""
import argparse
import importlib
import os
import time
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import roc_auc_score

from benchmarks.run_benchmark import ndcg_at_k, parse_resume_text
from src.config.skills import ALL_SKILLS, SKILL_DOMAIN
from src.config.weights import SKILL_SCORE_WEIGHT
from src.matching.matcher import (
    job_semantic_texts,
    match_resume_to_jobs,
    resume_semantic_texts,
    semantic_score_from_embeddings,
)
from src.matching.semantic import DEFAULT_MODEL, get_semantic_matcher
from src.parsing.skills_extraction import extract_skills

DATA_DIR = os.path.join("data", "external")
BASE_URL = "https://huggingface.co/datasets/cnamuangtoun/resume-job-description-fit/resolve/main"
RESULTS_PATH = os.path.join(os.path.dirname(__file__), "FIT_RESULTS.md")
LABEL_GRADE = {"No Fit": 0, "Potential Fit": 1, "Good Fit": 2}
K = 10
WEIGHT_GRID = [round(w, 2) for w in np.arange(0.0, 1.01, 0.05)]
# Models whose tuned train NDCG is within this of the best count as tied; the
# fastest of them is selected, since the app embeds on CPU.
TIE_TOLERANCE = 0.005
MODELS = [
    "all-MiniLM-L6-v2",
    "all-MiniLM-L12-v2",
    "BAAI/bge-small-en-v1.5",
    "all-mpnet-base-v2",
    "BAAI/bge-base-en-v1.5",
]

# Gemini 2.5 Flash list prices in USD per million tokens. Verify current pricing
# before relying on the estimate.
PRICE_IN_PER_M = 0.30
PRICE_OUT_PER_M = 2.50
EXTRACT_OUT_TOKENS = 600      # assumed output tokens per JD requirement extraction
JUDGE_OUT_TOKENS = 500        # assumed output tokens per resume/JD judgment
JUDGE_IN_TOKENS = 600 + 1500  # JD requirements (~600) + ~40 resume lines (~1,500)
ALPHA_GRID = [round(a, 1) for a in np.arange(0.0, 1.01, 0.1)]
CHECKPOINT_EVERY = 25


def load_split(split: str) -> pd.DataFrame:
    path = os.path.join(DATA_DIR, f"fit_{split}.csv")
    if not os.path.exists(path):
        os.makedirs(DATA_DIR, exist_ok=True)
        print(f"Downloading {split} split...")
        urllib.request.urlretrieve(f"{BASE_URL}/{split}.csv", path)
    df = pd.read_csv(path)
    df["grade"] = df["label"].map(LABEL_GRADE)
    return df


class Corpus:
    """Parsed resumes and structured JDs for every unique text in both splits."""

    def __init__(self, frames: list[pd.DataFrame]):
        both = pd.concat(frames)
        resume_texts = both["resume_text"].unique()
        jd_texts = both["job_description_text"].unique()
        print(f"Parsing {len(resume_texts)} resumes and {len(jd_texts)} job descriptions...")
        self.resumes = {t: parse_resume_text(t) for t in resume_texts}
        self.jobs = {t: {"id": i, "title": "", "company": "", "text": t,
                         "skills": extract_skills(t, ALL_SKILLS)}
                     for i, t in enumerate(jd_texts)}


def skill_scores(df: pd.DataFrame, split: str, corpus: Corpus) -> np.ndarray:
    """Production skill score (weighted overlap + context check) for each pair."""
    cache_path = os.path.join(DATA_DIR, f"fit_{split}_skill.csv")
    if os.path.exists(cache_path):
        return pd.read_csv(cache_path)["skill_score"].to_numpy()

    out = np.zeros(len(df))
    for resume_text, idx in df.groupby("resume_text").indices.items():
        resume = corpus.resumes[resume_text]
        jobs = [dict(corpus.jobs[df["job_description_text"].iat[i]], id=int(i)) for i in idx]
        for r in match_resume_to_jobs(jobs, resume["skills_all"], resume_data=resume, semantic=False):
            out[r["job_id"]] = r["score"]
    pd.DataFrame({"skill_score": out}).to_csv(cache_path, index=False)
    return out


def semantic_scores(frames: dict[str, pd.DataFrame], corpus: Corpus, model: str) -> tuple[dict, float]:
    """Production semantic score per pair under `model`; returns scores per split and chunks/sec."""
    slug = model.replace("/", "__")
    paths = {split: os.path.join(DATA_DIR, f"fit_{split}_semantic_{slug}.csv") for split in frames}
    timing_path = os.path.join(DATA_DIR, f"fit_timing_{slug}.txt")
    if all(os.path.exists(p) for p in paths.values()) and os.path.exists(timing_path):
        with open(timing_path) as f:
            speed = float(f.read())
        return {s: pd.read_csv(p)["semantic_score"].to_numpy() for s, p in paths.items()}, speed

    matcher = get_semantic_matcher(model)
    resume_parts = {t: resume_semantic_texts(r, r["skills_all"]) for t, r in corpus.resumes.items()}
    job_parts = {t: job_semantic_texts(j) for t, j in corpus.jobs.items()}
    texts = list(dict.fromkeys(
        [p for parts in resume_parts.values() for p in parts] + [p for parts in job_parts.values() for p in parts]
    ))
    n_chunks = sum(max(1, -(-len(t.split()) // 150)) for t in texts)
    print(f"[{model}] embedding {len(texts)} unique texts (~{n_chunks} chunks)...")
    start = time.perf_counter()
    embs = dict(zip(texts, matcher.encode_many(texts)))
    speed = n_chunks / (time.perf_counter() - start)

    out = {}
    for split, df in frames.items():
        scores = np.zeros(len(df))
        for i, (r_text, j_text) in enumerate(zip(df["resume_text"], df["job_description_text"])):
            res_embs = [embs[p] for p in resume_parts[r_text]]
            job_full, job_skills = (embs[p] for p in job_parts[j_text])
            scores[i] = semantic_score_from_embeddings(matcher, res_embs, job_full, job_skills)
        pd.DataFrame({"semantic_score": scores}).to_csv(paths[split], index=False)
        out[split] = scores
    with open(timing_path, "w") as f:
        f.write(str(speed))
    return out, speed


def tfidf_scores(df: pd.DataFrame) -> np.ndarray:
    vec = TfidfVectorizer(stop_words="english", max_features=50000)
    vec.fit(pd.concat([df["resume_text"], df["job_description_text"]]).unique())
    r = vec.transform(df["resume_text"])
    j = vec.transform(df["job_description_text"])
    return np.asarray(r.multiply(j).sum(axis=1)).ravel()  # rows are L2-normalized → cosine


def evaluate(df: pd.DataFrame, scores: np.ndarray, mask=None) -> dict:
    """Mean per-JD NDCG@K over JDs with at least one fit, plus pairwise ROC-AUC."""
    if mask is not None:
        df, scores = df[mask], scores[mask]
    grades = df["grade"].to_numpy()
    ndcgs = []
    for idx in df.groupby("job_description_text").indices.values():
        g = grades[idx]
        if g.max() == 0 or len(idx) < 2:
            continue
        order = np.argsort(-scores[idx], kind="stable")
        ndcgs.append(ndcg_at_k(list(g[order]), list(g), K))
    return {"ndcg": float(np.mean(ndcgs)), "auc": float(roc_auc_score(grades > 0, scores)), "n_jds": len(ndcgs)}


# ------------------------------------------------------- requirements scorer

def estimate_cost(jd_texts, n_pairs: int) -> dict:
    """Rough token and USD estimate for extracting `jd_texts` and judging `n_pairs` pairs."""
    jd_texts = list(jd_texts)
    extract_in = sum(len(t) / 4 for t in jd_texts)
    judge_in = n_pairs * JUDGE_IN_TOKENS
    tokens_in = extract_in + judge_in
    tokens_out = len(jd_texts) * EXTRACT_OUT_TOKENS + n_pairs * JUDGE_OUT_TOKENS
    cost = tokens_in / 1e6 * PRICE_IN_PER_M + tokens_out / 1e6 * PRICE_OUT_PER_M
    return {"n_jds": len(jd_texts), "n_pairs": n_pairs, "tokens_in": tokens_in,
            "tokens_out": tokens_out, "cost": cost}


def format_estimate(est: dict) -> str:
    return (f"LLM call estimate: {est['n_jds']} extraction calls (unique JDs) + {est['n_pairs']} judgment calls (pairs); "
            f"~{est['tokens_in']:,.0f} input tokens, ~{est['tokens_out']:,.0f} output tokens; "
            f"~${est['cost']:.2f} at ${PRICE_IN_PER_M}/M in, ${PRICE_OUT_PER_M}/M out (verify current pricing).")


def select_test_rows(df: pd.DataFrame, limit_jds=None) -> np.ndarray:
    """Row indices of the pairs for the first `limit_jds` test JDs (sorted by text); all if None."""
    jds = sorted(df["job_description_text"].unique())
    if limit_jds is not None:
        jds = jds[:limit_jds]
    return np.flatnonzero(df["job_description_text"].isin(set(jds)).to_numpy())


def sample_train_rows(df: pd.DataFrame, n: int, seed: int = 0) -> np.ndarray:
    """n pair indices spread across JDs (round-robin over shuffled JDs), deterministic."""
    rng = np.random.default_rng(seed)
    groups = [rng.permutation(idx) for _, idx in sorted(df.groupby("job_description_text").indices.items())]
    order = rng.permutation(len(groups))
    picked = []
    depth = 0
    while len(picked) < n and any(depth < len(g) for g in groups):
        for gi in order:
            if depth < len(groups[gi]) and len(picked) < n:
                picked.append(int(groups[gi][depth]))
        depth += 1
    return np.array(sorted(picked), dtype=int)


def _requirements_path(split: str) -> str:
    return os.path.join(DATA_DIR, f"fit_{split}_requirements.csv")


def _load_requirements_cache(path: str) -> dict:
    if not os.path.exists(path):
        return {}
    c = pd.read_csv(path)
    return {int(r): (float(s), str(m)) for r, s, m in zip(c["row"], c["score"], c["method"])}


def _save_requirements_cache(path: str, cache: dict):
    rows = sorted(cache)
    pd.DataFrame({"row": rows, "score": [cache[r][0] for r in rows],
                  "method": [cache[r][1] for r in rows]}).to_csv(path, index=False)


def pending_rows(split: str, rows) -> list:
    """Rows not yet scored in the requirements cache."""
    cache = _load_requirements_cache(_requirements_path(split))
    return [int(r) for r in rows if int(r) not in cache]


def requirements_scores(df: pd.DataFrame, split: str, corpus, rows, workers: int = 8,
                        llm=None, checkpoint_every: int = CHECKPOINT_EVERY) -> dict:
    """LLM requirement-level score per row index: {row: (score, method)}. Cached and resumable."""
    build_fit_report = importlib.import_module("src.requirements").build_fit_report
    os.makedirs(DATA_DIR, exist_ok=True)
    path = _requirements_path(split)
    cache = _load_requirements_cache(path)
    todo = [int(r) for r in rows if int(r) not in cache]
    results = dict(cache)

    def one(i):
        resume = corpus.resumes[df["resume_text"].iat[i]]
        job = corpus.jobs[df["job_description_text"].iat[i]]
        report = build_fit_report(resume, job, llm=llm)
        return i, float(report.fit_score), str(report.method)

    if todo:
        done = 0
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            for i, score, method in pool.map(one, todo):
                done += 1
                results[i] = (score, method)
                # Fallbacks usually mean the LLM call failed; leave them out of the
                # cache so a rerun retries them instead of freezing a degraded score.
                if method != "fallback_hybrid":
                    cache[i] = (score, method)
                if done % checkpoint_every == 0:
                    _save_requirements_cache(path, cache)
                    print(f"[requirements:{split}] {done}/{len(todo)} pairs")
        _save_requirements_cache(path, cache)
    return {int(r): results[int(r)] for r in rows}


def select_alpha(train_df: pd.DataFrame, rows, req: np.ndarray, sem: np.ndarray) -> tuple:
    """Best alpha for alpha*req + (1-alpha)*sem by train NDCG over `rows`; ties go to the lower alpha."""
    mask = np.zeros(len(train_df), dtype=bool)
    mask[list(rows)] = True
    sweep = [(a, evaluate(train_df, a * req + (1 - a) * sem, mask)["ndcg"]) for a in ALPHA_GRID]
    best = max(sweep, key=lambda x: (round(x[1], 12), -x[0]))
    return best[0], sweep


def jd_domain(job: dict) -> str:
    """The domain contributing the most extracted skills, or 'Unrecognized'."""
    counts = Counter(SKILL_DOMAIN[s] for s in job["skills"])
    return counts.most_common(1)[0][0] if counts else "Unrecognized"


def run_requirements(args, frames, corpus, best, systems) -> list:
    """Run the LLM requirement scorer and return the FIT_RESULTS.md section lines."""
    train, test = frames["train"], frames["test"]
    test_rows = select_test_rows(test, args.limit_jds)
    train_rows = sample_train_rows(train, args.train_sample) if args.train_sample > 0 else np.array([], dtype=int)

    todo = {"test": pending_rows("test", test_rows), "train": pending_rows("train", train_rows)}
    jd_texts = {frames[sp]["job_description_text"].iat[i] for sp, rows in todo.items() for i in rows}
    est = estimate_cost(jd_texts, sum(len(r) for r in todo.values()))
    print(format_estimate(est))
    print(f"({len(test_rows)} test pairs and {len(train_rows)} train pairs selected; cached pairs are not re-run.)")
    if est["n_pairs"] and not args.yes:
        if input("Proceed with LLM calls? [y/N] ").strip().lower() not in ("y", "yes"):
            raise SystemExit("Aborted.")

    test_req = requirements_scores(test, "test", corpus, test_rows, args.workers)
    req_test = np.zeros(len(test))
    for i, (sc, _) in test_req.items():
        req_test[i] = sc
    n_fallback = sum(m == "fallback_hybrid" for _, m in test_req.values())

    sem_best = best["sem"]
    alpha = None
    if len(train_rows):
        train_req = requirements_scores(train, "train", corpus, train_rows, args.workers)
        req_train = np.zeros(len(train))
        for i, (sc, _) in train_req.items():
            req_train[i] = sc
        n_fallback += sum(m == "fallback_hybrid" for _, m in train_req.values())
        alpha, _ = select_alpha(train, train_rows, req_train, sem_best["train"])
        print(f"Selected alpha={alpha} on {len(train_rows)} train pairs.")
    print(f"{n_fallback} pairs fell back to the hybrid scorer.")

    mask = np.zeros(len(test), dtype=bool)
    mask[test_rows] = True
    rows = {name: evaluate(test, s, mask) for name, s in systems.items()}
    rows["Requirements (rubric only)"] = evaluate(test, req_test, mask)
    if alpha is not None:
        rows[f"Requirements + semantic blend (alpha={alpha})"] = evaluate(
            test, alpha * req_test + (1 - alpha) * sem_best["test"], mask)

    from src.llm import DEFAULT_MODEL as LLM_DEFAULT
    model_name = os.environ.get("GEMINI_MODEL", LLM_DEFAULT)
    n_jds = test.loc[test_rows, "job_description_text"].nunique()
    blend = (f"Blend alpha = {alpha} (alpha * requirements + (1 - alpha) * semantic, tuned on {len(train_rows)} train pairs)."
             if alpha is not None else "No blend tuned (--train-sample 0).")
    lines = ["", "## Requirement-level scorer (LLM)", "",
             f"Every row is evaluated on the same subset: the first {n_jds} test JDs (sorted), "
             f"{len(test_rows)} of {len(test)} pairs. LLM model: {model_name}. "
             f"Pairs that fell back to the hybrid scorer: {n_fallback}. {blend}", "",
             f"| Scorer | NDCG@{K} | ROC-AUC (fit vs. no fit) | JDs |", "|---|---|---|---|"]
    lines += [f"| {name} | {m['ndcg']:.3f} | {m['auc']:.3f} | {m['n_jds']} |" for name, m in rows.items()]
    return lines


def main(argv=None):
    parser = argparse.ArgumentParser(description="Resume/JD fit benchmark")
    parser.add_argument("--models", nargs="+", default=MODELS, help="Embedding models to compare")
    parser.add_argument("--scorer", choices=["hybrid", "requirements"], default="hybrid",
                        help="hybrid = embeddings + skills only; requirements also runs the LLM scorer")
    parser.add_argument("--limit-jds", type=int, default=None,
                        help="Evaluate the requirements scorer on the first N test JDs")
    parser.add_argument("--train-sample", type=int, default=0,
                        help="Train pairs used to tune the requirements/semantic blend")
    parser.add_argument("--workers", type=int, default=8, help="Parallel LLM calls")
    parser.add_argument("--yes", action="store_true", help="Skip the cost confirmation")
    args = parser.parse_args(argv)

    if args.scorer == "requirements":
        from src.llm import llm_available
        if not llm_available():
            raise SystemExit("The requirements scorer needs an LLM, but none is available "
                             "(set GEMINI_API_KEY). Aborting without any calls.")

    frames = {"train": load_split("train"), "test": load_split("test")}
    corpus = Corpus(list(frames.values()))
    train, test = frames["train"], frames["test"]
    skill = {s: skill_scores(df, s, corpus) for s, df in frames.items()}

    def blend(split, sem, w):
        return w * skill[split] + (1 - w) * sem[split]

    rows = []
    for model in args.models:
        sem, speed = semantic_scores(frames, corpus, model)
        sweep = [(w, evaluate(train, blend("train", sem, w))["ndcg"]) for w in WEIGHT_GRID]
        w_best, train_ndcg = max(sweep, key=lambda x: x[1])
        row = {
            "model": model, "speed": speed, "w": w_best, "train_ndcg": train_ndcg,
            "sem_only": evaluate(test, sem["test"]),
            "tuned": evaluate(test, blend("test", sem, w_best)),
            "sem": sem, "sweep": sweep,
        }
        rows.append(row)
        print(f"[{model}] w={w_best} train NDCG={train_ndcg:.3f} test NDCG={row['tuned']['ndcg']:.3f} "
              f"AUC={row['tuned']['auc']:.3f} ({speed:.0f} chunks/s)")

    top = max(r["train_ndcg"] for r in rows)
    best = max((r for r in rows if r["train_ndcg"] >= top - TIE_TOLERANCE), key=lambda r: r["speed"])
    baseline = next((r for r in rows if r["model"] == DEFAULT_MODEL), rows[0])
    rng = np.random.default_rng(0)
    systems = {
        "Random": rng.random(len(test)),
        "TF-IDF cosine": tfidf_scores(test),
        "Weighted skills only": skill["test"],
        f"Hybrid, {baseline['model']}, w={SKILL_SCORE_WEIGHT} (shipped config)":
            blend("test", baseline["sem"], SKILL_SCORE_WEIGHT),
        f"Hybrid, {best['model']}, w={best['w']} (selected on train)": blend("test", best["sem"], best["w"]),
    }
    results = {name: evaluate(test, s) for name, s in systems.items()}

    req_section = []
    if args.scorer == "requirements":
        req_section = run_requirements(args, frames, corpus, best, systems)

    domains = test["job_description_text"].map(lambda t: jd_domain(corpus.jobs[t]))
    domain_rows = []
    for domain in sorted(domains.unique()):
        mask = (domains == domain).to_numpy()
        if test[mask]["job_description_text"].nunique() < 3:
            continue
        domain_rows.append((domain, evaluate(test, skill["test"], mask),
                            evaluate(test, systems[list(systems)[-1]], mask)))

    lines = ["# Resume/JD Fit Benchmark", "",
             "Dataset: [cnamuangtoun/resume-job-description-fit]"
             "(https://huggingface.co/datasets/cnamuangtoun/resume-job-description-fit) — "
             f"{len(train)} train / {len(test)} test pairs; job descriptions are disjoint across splits. "
             f"Model and blend weight selected on train only (models within {TIE_TOLERANCE} train NDCG "
             "of the best count as tied; the fastest is selected); "
             f"test has {results['Random']['n_jds']} job descriptions, "
             "each ranking its labeled candidates.", "",
             "## Embedding models", "",
             f"| Model | Encode speed (chunks/s, CPU) | Tuned w | Train NDCG@{K} | Test NDCG@{K}, semantic only "
             f"| Test NDCG@{K}, hybrid | Test ROC-AUC, hybrid |",
             "|---|---|---|---|---|---|---|"]
    for r in rows:
        mark = " **(selected)**" if r is best else ""
        lines.append(f"| {r['model']}{mark} | {r['speed']:.0f} | {r['w']} | {r['train_ndcg']:.3f} | "
                     f"{r['sem_only']['ndcg']:.3f} | {r['tuned']['ndcg']:.3f} | {r['tuned']['auc']:.3f} |")

    lines += ["", "## Test results", "", f"| Scorer | NDCG@{K} | ROC-AUC (fit vs. no fit) |", "|---|---|---|"]
    lines += [f"| {name} | {m['ndcg']:.3f} | {m['auc']:.3f} |" for name, m in results.items()]

    lines += ["", "## By job domain (selected configuration)", "",
              "Domain = the skill domain contributing the most skills extracted from the job description.", "",
              f"| Domain | Test JDs | Skills-only NDCG@{K} | Hybrid NDCG@{K} |", "|---|---|---|---|"]
    lines += [f"| {d} | {h['n_jds']} | {s['ndcg']:.3f} | {h['ndcg']:.3f} |" for d, s, h in domain_rows]

    lines += ["", f"## Train sweep for {best['model']} (NDCG@{K} vs. SKILL_SCORE_WEIGHT)", "",
              "| w | Train NDCG |", "|---|---|"]
    lines += [f"| {w} | {n:.3f} |" for w, n in best["sweep"]]
    lines += req_section
    report = "\n".join(lines) + "\n"
    print(report)
    with open(RESULTS_PATH, "w", encoding="utf-8") as f:
        f.write(report)
    print(f"Wrote {RESULTS_PATH}")


if __name__ == "__main__":
    main()
