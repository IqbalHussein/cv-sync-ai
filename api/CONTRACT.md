# CVSyncAI 2.0 API contract

Stateless JSON API. The browser keeps the resume and saved jobs (localStorage) and sends what each call needs.
All models are defined in `src/schemas.py`; the field lists there are authoritative. Base URL comes from
`NEXT_PUBLIC_API_URL` in the frontend. Errors use FastAPI's default shape `{"detail": "<message>"}` with
4xx for bad input and 503 when the LLM is unavailable (`{"detail": "...", "code": "llm_unavailable"}`).

| Method & path | Request body | Response | Notes |
|---|---|---|---|
| `GET /health` | – | `{"status": "ok", "llm": bool, "version": "2.0.0"}` | `llm` = Gemini key configured |
| `POST /resume` | multipart `file` (.pdf/.txt, ≤ 5 MB) **or** JSON `{"text": str}` | `Resume` | Parsed resume incl. numbered `lines` |
| `POST /jobs/import` | `{"url": str}` **or** `{"text": str}` | `{"jobs": Job[], "skipped": int}` | URL may be a single posting or a whole Greenhouse/Lever/Ashby board; text uses `====` separators or a single posting |
| `POST /rank` | `{"resume": Resume, "jobs": Job[]}` | `{"ranked": RankedJob[]}` | Fast hybrid pass, no LLM |
| `POST /fit-report` | `{"resume": Resume, "job": Job}` | `FitReport` | LLM; falls back to `method: "fallback_hybrid"` with empty requirements if LLM unavailable |
| `POST /tailor` | `{"resume": Resume, "job": Job, "fit_report": FitReport \| null}` | `TailorResult` | LLM; 503 without it |
| `POST /cover-letter` | `{"resume": Resume, "job": Job, "fit_report": FitReport \| null}` | `CoverLetter` | LLM; 503 without it |
| `POST /market-gaps` | `{"resume": Resume, "jobs": Job[], "fit_reports": FitReport[], "threshold": float = 0.7}` | `MarketGapReport` | No LLM |
| `POST /export/resume?format=docx\|pdf` | `{"resume": Resume, "accepted_bullets": TailoredBullet[]}` | file bytes | Accepted bullets replace their source lines; other lines kept in order |
| `POST /export/cover-letter?format=docx\|pdf` | `{"text": str, "job": Job}` | file bytes | |

Sample responses for every endpoint live in `frontend/fixtures/` (one file per endpoint, e.g. `fit-report.json`).
