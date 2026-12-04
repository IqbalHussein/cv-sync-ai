# CVSyncAI API

Endpoints: see `CONTRACT.md`.

    uvicorn api.main:app --reload      # http://127.0.0.1:8000/docs

Environment variables:

| Var | Default | Meaning |
|---|---|---|
| `GEMINI_API_KEY` | - | enables LLM endpoints (`/tailor`, `/cover-letter`, LLM `/fit-report`) |
| `CORS_ORIGINS` | `http://localhost:3000` | comma-separated allowed origins |
| `CORS_ALLOW_VERCEL_PREVIEWS` | - | `1` also allows `https://*.vercel.app` |
| `LLM_RATE_LIMIT` | `30` | LLM requests per IP per 10 minutes |
| `CVSYNC_SKIP_WARMUP` | - | `1` skips background model loading (tests) |
