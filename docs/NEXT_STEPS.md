# CVSyncAI 2.0: next steps (handoff)

Branch: `claude/zealous-franklin-bq65xo`. 2.0 is built (frontend/, api/, src/), tests and CI pass.
Remaining work needs `GEMINI_API_KEY` in the shell (check with `test -n "$GEMINI_API_KEY"`; never print it).

## 1. Real-model smoke test (cents)
Run `src.requirements.build_fit_report`, `src.generation.tailor.tailor_resume` and
`src.generation.cover_letter.generate_grounded_cover_letter` on `data/resume.txt` (via
`src.parsing.resume_parser.parse_resume_from_file`) and two live postings from `src.intake.import_jobs`
(e.g. `https://boards.greenhouse.io/airbnb`, `https://jobs.ashbyhq.com/ramp`). Check `method == "requirements"`,
citations point at real `L<n>` lines, and Gemini accepts the structured-output schemas. If Gemini rejects a schema
(defaults, Literals), pass a stripped reply model to `generate_json` and validate into `src/schemas.py` afterwards.

## 2. Pilot
```bash
python -m benchmarks.fit_benchmark --scorer requirements --models all-MiniLM-L6-v2 --limit-jds 5 --yes --workers 4
```
First run downloads the dataset to `data/external/` and computes MiniLM semantic scores (slow once, cached).
Expect ~0 fallbacks; drop `--workers` to 2 if rate limits show up.

## 3. Full run
```bash
python -m benchmarks.fit_benchmark --scorer requirements --models all-MiniLM-L6-v2 --train-sample 300 --workers 4
```
Prints a cost estimate first (expected ~$3–4 on Gemini 2.5 Flash). Agreed budget: proceed if ≤ $10, otherwise ask.
Per-pair results are cached, so interruptions resume.

## 4. Report
Commit the regenerated `benchmarks/FIT_RESULTS.md` and replace the README line
"Requirement-level scorer results: pending first run" with the real numbers, whether or not the new scorer wins.
Baseline to beat: hybrid test NDCG@10 0.738–0.744, ROC-AUC 0.606–0.616. If the blend wins, propose (don't silently
ship) using it for the app's `fit_score`, which is currently rubric-only.

## After that
Deploy: backend via `deploy/huggingface/README.md` (or `render.yaml`), frontend on Vercel (`frontend/README.md`).
Needs the user's hosting account and explicit go-ahead before anything is made public.
