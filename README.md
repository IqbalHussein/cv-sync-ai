# CVSyncAI

CVSyncAI compares a resume with a job posting and shows where the resume meets the job's requirements,
where it does not, and what to do about it.

- **Fit report.** For each job, the posting is split into atomic requirements (must-have or nice-to-have).
  Each requirement is judged against numbered lines of the resume, and each judgment cites the lines it
  relied on. A fixed rubric turns the judgments into a score: must-haves weigh 2 and nice-to-haves 1; met
  earns full credit, partial half, gap none; any must-have gap caps the score. Without an LLM, or when a
  posting yields no checkable requirements, the score falls back to skill overlap plus embedding similarity
  and is marked `fallback_hybrid` in the response.
- **Grounded tailoring.** The LLM rewrites existing resume lines to foreground evidence for a job. Each
  rewritten bullet cites one or two source lines. A check flags rewrites that introduce a number, entity or
  skill absent from the cited lines (`unsupported_number`, `unsupported_entity`, `unsupported_skill`) or cite
  lines that do not exist (`invalid_citation`). Flagged parts of a rewrite are highlighted, and you accept or
  reject each rewrite. Cover letters are drafted from the same resume and fit report.
- **Learn next.** Across the jobs you have saved, the app finds the skills whose addition would move the most
  jobs over the fit threshold, and links learning resources for them. Without fit reports, it falls back to
  counting how many saved postings list each missing skill.
- **Job import.** Paste a link or the posting text. Greenhouse, Lever and Ashby boards are read through their
  public job APIs. Other URLs are read from JSON-LD or the page text. Postings with no identifiable title or
  company are skipped and counted.
- **Export.** The tailored resume and the cover letter export as DOCX or PDF.

## Architecture

| Part | Path | Role |
|---|---|---|
| Web app | `frontend/` | Next.js (App Router, TypeScript), Tailwind CSS v4. Client state lives in the browser. |
| API | `api/` | FastAPI. HTTP endpoints, request validation, CORS, rate limiting. Contract in `api/CONTRACT.md`. |
| Engine | `src/` | Parsing, skill extraction, matching, requirement fit scoring, generation, job intake, learning, LLM client. Pydantic schemas in `src/schemas.py`. |
| Legacy app | `streamlit_app.py` | The 1.x Streamlit interface. Still runs; not the 2.0 interface. |
| CLI | `main.py` | Ranks a jobs file against a resume from the command line. |

## Local development

### API

Requires Python 3.11 (see `.python-version`).

```bash
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env              # set GEMINI_API_KEY only if you have one
set -a; . ./.env; set +a          # the API does not read .env itself; this exports it
uvicorn api.main:app --reload     # http://127.0.0.1:8000/docs
```

Leave `GEMINI_API_KEY` unset (or remove the placeholder line) if you do not have a key. With a placeholder
value the API reports the LLM as available, and LLM calls then fail with a 503. Only `GEMINI_API_KEY`
enables the LLM endpoints (`/tailor`, `/cover-letter`, and the LLM path of `/fit-report`). The other
environment variables are listed in `api/README.md`.

### Web app

```bash
cd frontend
npm install
npm run dev     # fixture mode: serves bundled sample data, no API needed
```

To use the running API instead:

```bash
NEXT_PUBLIC_USE_FIXTURES=0 NEXT_PUBLIC_API_URL=http://localhost:8000 npm run dev
```

The API allows `http://localhost:3000` by default, which is where `next dev` serves.

## Deploy

- **API:** a Docker image built from `api/Dockerfile` (build context: repository root). Hugging Face Docker
  Space and Render are both documented in `deploy/huggingface/README.md`. `render.yaml` is the Render Blueprint.
- **Web app:** Vercel with Root Directory `frontend`. Production environment variables are in `frontend/README.md`.

## CLI

Match a resume against a file of job postings (postings separated by `====`):

```bash
python main.py
python main.py --jobs data/test_jobs.txt --resume data/resume.txt --out data --top 10
```

| Flag | Default | Description |
| --- | --- | --- |
| `--jobs` | `sample-postings.txt` | Job postings file |
| `--resume` | `data/resume.pdf` if present, else `data/resume.txt` | Resume (`.txt` or `.pdf`) |
| `--out` | `data` | Directory for `structured_jobs.json`, `resume_structured.json`, `match_report.json` |
| `--top` | `5` | Number of matches printed |

The CLI ranks jobs with the hybrid matcher, which blends weighted skill overlap with semantic similarity.
The blend is `SKILL_SCORE_WEIGHT` in `src/config/weights.py`; it is currently 0.0, so ranking is purely semantic.

## Legacy Streamlit app

```bash
streamlit run streamlit_app.py
```

Upload a resume (`.txt`/`.pdf`) and a job postings file (`.txt`). The app ranks matches, shows matched and
missing skills with evidence, suggests learning resources, drafts cover letters (requires `GEMINI_API_KEY`)
with PDF export, and warns when postings were skipped because no title or company could be identified.

## Benchmark

`benchmarks/` holds a hand-labeled dataset (6 resumes, 30 job postings across 6 role families, 20 adversarial
extraction sentences) and a runner that measures:
- **Skill extraction** precision/recall/F1 vs. a naive substring-matching baseline
- **Ranking quality** (NDCG@5, MRR, Precision@5) for the hybrid scorer vs. keyword, TF-IDF and embedding-only baselines
- **Throughput** of the hybrid ranker

```bash
python -m benchmarks.run_benchmark          # writes benchmarks/RESULTS.md
python -m benchmarks.run_benchmark --no-semantic   # skip the embedding model
```

`--out PATH` writes the report elsewhere and `--json PATH` also writes the raw metrics. CI runs
`--no-semantic` and then `python -m benchmarks.check_regression` to fail the build if CVSyncAI's extraction
F1 drops below 0.97 or the best non-semantic ranker's NDCG@5 drops below 0.903.

`benchmarks/fit_benchmark.py` evaluates the scorer on the public [resume-job-description-fit](https://huggingface.co/datasets/cnamuangtoun/resume-job-description-fit) dataset (8,000 labeled resume/JD pairs). It tunes `SKILL_SCORE_WEIGHT` on the train split and reports per-job NDCG@10 and ROC-AUC on the held-out test split. The data downloads to `data/external/` on first run. Scoring takes a while on CPU; the scores are cached, so later runs take seconds.
```bash
python -m benchmarks.fit_benchmark          # writes benchmarks/FIT_RESULTS.md
```

The requirement-level scorer (the fit report above, applied to the same dataset) runs only with `--scorer requirements`.
It makes one LLM call per requirement extraction and per judgment, so it costs money and needs `GEMINI_API_KEY`.
Limit the run with `--limit-jds` and `--train-sample`; `--yes` skips the cost confirmation.
```bash
python -m benchmarks.fit_benchmark --scorer requirements --limit-jds 20 --train-sample 200
```

Requirement-level scorer results: pending first run

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

Tests use a fake LLM (`set_llm` in `src/llm.py`) and mocked HTTP transports, so they do not call Gemini or job sites. CI (`.github/workflows/ci.yml`) runs
pytest, the benchmark regression gate, and the frontend lint and fixture-mode build on every push and pull request.

## Privacy

- **The API keeps no database of resumes or postings.** Uploaded PDFs are written to a temporary file for parsing and
  deleted when the request ends. The embedding model and spaCy run locally on the server.
- **The LLM cache is on the server's disk.** Replies are cached by a hash of the prompt so repeat requests do
  not pay twice. Prompts contain resume text, so the cache holds resume-derived content. The default location is
  `data/cache/llm` (set `CVSYNC_LLM_CACHE` to move it). The Docker image writes to `/tmp`, which is cleared on restart.
- **Resume text goes to Google Gemini** for the AI features (requirement extraction and judgment, tailoring,
  cover letters) when `GEMINI_API_KEY` is configured. Without a key, no resume text leaves the server.
- **The web app keeps your data in your browser.** The resume, saved jobs, rankings, reports and accept/reject
  decisions are stored in `localStorage`. "Clear all my data" is on the My resume page.
- Job import fetches the posting URL you give, and only that URL and the public board APIs it points to.
