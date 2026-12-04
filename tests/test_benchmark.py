import sys
import types

import numpy as np
import pandas as pd
import pytest

from benchmarks import fit_benchmark as fb
from benchmarks.dataset import JOBS, RESUMES, relevance
from benchmarks.run_benchmark import ndcg_at_k, run_extraction
from src.config.weights import SKILL_SCORE_WEIGHT


def test_extraction_f1_does_not_regress():
    results = run_extraction()
    ours = results["spaCy EntityRuler (CVSyncAI)"]
    baseline = results["Naive substring baseline"]
    assert ours["f1"] >= 0.95
    assert ours["precision"] > baseline["precision"]


def test_every_family_has_a_resume_and_postings():
    families = {r["family"] for r in RESUMES}
    assert families == {j["family"] for j in JOBS}
    assert all(relevance(f, f) == 2 for f in families)


def test_ndcg_perfect_and_reversed():
    rels = [2, 2, 1, 0, 0]
    assert ndcg_at_k(rels, rels, 5) == 1.0
    assert ndcg_at_k(rels[::-1], rels, 5) < ndcg_at_k([2, 1, 2, 0, 0], rels, 5) < 1.0


# ---------------------------------------------- requirements scorer (fit benchmark)

def _df():
    rows = []
    for j in range(3):
        for r, label in enumerate(["Good Fit", "Potential Fit", "No Fit", "No Fit"]):
            rows.append({"resume_text": f"resume {j}-{r}", "job_description_text": f"jd {j} " * 20,
                         "label": label})
    df = pd.DataFrame(rows)
    df["grade"] = df["label"].map(fb.LABEL_GRADE)
    return df


class _Corpus:
    def __init__(self, df):
        self.resumes = {t: {"text": t} for t in df["resume_text"]}
        self.jobs = {t: {"text": t} for t in df["job_description_text"]}


@pytest.fixture
def fake_requirements(monkeypatch, tmp_path):
    calls = []

    def build_fit_report(resume, job, llm=None, matcher=None):
        calls.append(resume["text"])
        good = resume["text"].endswith("-0")
        method = "fallback_hybrid" if resume["text"] == "resume 0-3" else "requirements"
        return types.SimpleNamespace(fit_score=0.9 if good else 0.1, method=method)

    mod = types.ModuleType("src.requirements")
    mod.build_fit_report = build_fit_report
    monkeypatch.setitem(sys.modules, "src.requirements", mod)
    monkeypatch.setattr(fb, "DATA_DIR", str(tmp_path))
    return calls


def test_shipped_weight_is_train_selected():
    assert SKILL_SCORE_WEIGHT == 0.0


def test_estimate_cost_arithmetic():
    est = fb.estimate_cost(["x" * 4000, "y" * 400], 10)
    assert est["n_jds"] == 2 and est["n_pairs"] == 10
    assert est["tokens_in"] == pytest.approx(1000 + 100 + 10 * 2100)
    assert est["tokens_out"] == 2 * 600 + 10 * 500
    expected = est["tokens_in"] / 1e6 * 0.30 + est["tokens_out"] / 1e6 * 2.50
    assert est["cost"] == pytest.approx(expected)
    assert "2 extraction calls" in fb.format_estimate(est)


def test_row_selection_is_deterministic_and_limited():
    df = _df()
    rows = fb.select_test_rows(df, 2)
    assert df.loc[rows, "job_description_text"].nunique() == 2
    assert list(rows) == list(fb.select_test_rows(df, 2))
    assert len(fb.select_test_rows(df, None)) == len(df)
    s1, s2 = fb.sample_train_rows(df, 6), fb.sample_train_rows(df, 6)
    assert list(s1) == list(s2) and len(s1) == 6
    assert df.loc[s1, "job_description_text"].nunique() == 3


def test_requirements_scores_cache_and_resume(fake_requirements, tmp_path):
    df, calls = _df(), fake_requirements
    corpus = _Corpus(df)
    first = fb.requirements_scores(df, "test", corpus, [0, 1, 2], workers=2, checkpoint_every=2)
    assert len(calls) == 3
    assert first[0] == (0.9, "requirements") and first[1][0] == 0.1
    assert (tmp_path / "fit_test_requirements.csv").exists()
    assert fb.pending_rows("test", [0, 1, 2, 3]) == [3]
    second = fb.requirements_scores(df, "test", corpus, [1, 2, 3, 4], workers=2)
    assert len(calls) == 5  # only rows 3 and 4 were new
    assert second[1] == first[1]
    assert second[3][1] == "fallback_hybrid"


def test_select_alpha_picks_best_blend():
    df = _df()
    rows = np.arange(len(df))
    perfect = df["grade"].to_numpy() / 2.0
    noise = np.random.default_rng(0).random(len(df))
    alpha, sweep = fb.select_alpha(df, rows, perfect, noise)
    assert alpha > 0.0 and len(sweep) == 11 and max(n for _, n in sweep) == 1.0
    alpha, _ = fb.select_alpha(df, rows, noise, perfect)
    assert alpha == 0.0
    alpha, _ = fb.select_alpha(df, rows, perfect, perfect)  # ties go to the lower alpha
    assert alpha == 0.0


def test_hybrid_scorer_is_default():
    src = open(fb.__file__, encoding="utf-8").read()
    assert 'default="hybrid"' in src and 'choices=["hybrid", "requirements"]' in src


def test_requirements_fallbacks_are_not_cached(tmp_path, monkeypatch):
    import sys
    import types

    import pandas as pd

    from benchmarks import fit_benchmark as fb
    from src.schemas import FitReport

    monkeypatch.setattr(fb, "DATA_DIR", str(tmp_path))
    calls = []

    def fake_build(resume, job, llm=None):
        calls.append(job["text"])
        method = "fallback_hybrid" if job["text"] == "bad" else "requirements"
        return FitReport(job_id="0", requirements=[], judgments=[], fit_score=0.5,
                         must_have_gaps=0, method=method)

    monkeypatch.setitem(sys.modules, "src.requirements", types.SimpleNamespace(build_fit_report=fake_build))
    df = pd.DataFrame({"resume_text": ["r", "r"], "job_description_text": ["good", "bad"]})
    corpus = types.SimpleNamespace(resumes={"r": {}}, jobs={"good": {"text": "good"}, "bad": {"text": "bad"}})

    first = fb.requirements_scores(df, "test", corpus, [0, 1], workers=1)
    assert first[1][1] == "fallback_hybrid"
    calls.clear()
    fb.requirements_scores(df, "test", corpus, [0, 1], workers=1)
    assert calls == ["bad"]  # the good pair came from cache, the fallback was retried


def test_llm_backoff_uses_server_retry_delay():
    from src.llm import _backoff_seconds, _is_rate_limit

    class E(Exception):
        code = 429

    e = E("429 RESOURCE_EXHAUSTED {'retryDelay': '23s'}")
    assert _is_rate_limit(e)
    assert _backoff_seconds(e, 0) == 23.0
    assert _backoff_seconds(Exception("other"), 10) == 60.0


def test_llm_billing_error_is_not_a_rate_limit():
    from src.llm import _is_billing_error, _is_rate_limit

    class E(Exception):
        code = 402

    e = E("402 RESOURCE_EXHAUSTED. Your prepayment credits are depleted.")
    assert _is_billing_error(e)
    assert not _is_rate_limit(e)


def test_llm_billing_error_fails_fast(monkeypatch, tmp_path):
    import types as pytypes

    import pytest
    from pydantic import BaseModel

    from src import llm as llm_mod

    class E(Exception):
        code = 402

    calls = []

    class Models:
        def generate_content(self, **kw):
            calls.append(kw)
            raise E("402 RESOURCE_EXHAUSTED. Your prepayment credits are depleted.")

    client = pytypes.SimpleNamespace(models=Models())
    monkeypatch.setattr("src.generation.get_gemini_client", lambda: client)
    monkeypatch.setattr(llm_mod.time, "sleep", lambda s: pytest.fail("billing errors must not back off"))

    class Reply(BaseModel):
        ok: bool

    with pytest.raises(llm_mod.LLMBillingError):
        llm_mod.GeminiLLM(model="m", cache_dir=tmp_path).generate_json("p", Reply)
    assert len(calls) == 1
