---
title: CVSyncAI API
sdk: docker
app_port: 7860
---

# CVSyncAI API

FastAPI service behind the CVSyncAI web app: resume parsing, job import from links and boards,
requirement-level fit reports, grounded tailoring and cover letters (LLM), market gaps, and DOCX/PDF export.
Interactive docs are at `/docs`; the endpoint contract is in `api/CONTRACT.md` in the repository.

The block above is the Space front matter. Hugging Face reads it from the `README.md` at the root of the
Space repository, so this file doubles as the Space README. The deploy steps below are written for the
repository; the Space README is not used by the app.

## Deploy to a Hugging Face Docker Space

The Space builds the Dockerfile at its repository root. Keep the repository layout intact and add two
files at the root of the Space: `Dockerfile` (a copy of `api/Dockerfile`) and `README.md` (a copy of
this file, which carries the front matter). The `.dockerignore` at the repository root is used as is.

1. **Create the Space.** On huggingface.co, New Space, SDK "Docker", template "Blank", and the free CPU hardware.
   Note the Space URL (`https://<user>-<space>.hf.space`).

2. **Build a deploy branch.** Run from a checkout of this repository:

   ```bash
   git checkout -b hf-deploy main
   cp api/Dockerfile Dockerfile
   cp deploy/huggingface/README.md README.md
   git add Dockerfile README.md
   git commit -m "Hugging Face Space files"
   ```

   This branch is only for the Space. Do not merge it back into `main`.

3. **Push it to the Space.** Use your Hugging Face username and a write access token (Settings, Access
   Tokens) as the password:

   ```bash
   git push https://huggingface.co/spaces/<user>/<space> hf-deploy:main
   ```

   To update later, run `git checkout -B hf-deploy main`, repeat step 2, and push with `--force`.

4. **Set secrets and variables.** In the Space, Settings, "Variables and secrets":
   - Secret `GEMINI_API_KEY`: needed for the LLM endpoints (`/tailor`, `/cover-letter`, and the
     requirement-level fit report). Without it the API still runs; those endpoints return 503 or fall back.
   - Variable `CORS_ORIGINS`: `https://<your-vercel-app>.vercel.app` (comma-separated if you have several).
     Without it, browsers on your frontend origin are blocked.
   - Optional variables: `CORS_ALLOW_VERCEL_PREVIEWS=1` (also allow every `*.vercel.app` preview URL),
     `GEMINI_MODEL`, `LLM_RATE_LIMIT` (LLM requests per IP per 10 minutes, default 30).

5. **Check the build.** The build installs CPU torch, the requirements, and the embedding model; it
   takes several minutes. When the Space is running, open `https://<user>-<space>.hf.space/health`.
   It should return `{"status": "ok", "llm": true, "version": "2.0.0"}` (`llm` is false without the key).

6. **Point the frontend at it.** Set `NEXT_PUBLIC_API_URL=https://<user>-<space>.hf.space` in the Vercel
   project (see `frontend/README.md`) and redeploy the frontend.

The Space is public, so anyone with the URL can call the API. Only the LLM endpoints are rate limited.

## Deploy to Render (alternative)

The repository root has `render.yaml`, a Blueprint for a Docker web service built from `api/Dockerfile`
with the health check `/health`.

1. In Render, New, Blueprint, and select this repository.
2. When prompted, set `GEMINI_API_KEY` (secret, not stored in the repository) and replace the
   `CORS_ORIGINS` placeholder with your Vercel origin.
3. Render sets `PORT`; the image reads it. No other port configuration is needed.
4. The app loads torch and two NLP models at startup, so the free and smallest instance sizes may not
   have enough memory. Check memory use after the first deploy and pick a larger plan if it is close to the limit.
5. Set `NEXT_PUBLIC_API_URL` to the Render service URL in the frontend project.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `GEMINI_API_KEY` | none | Enables the LLM endpoints. Secret. |
| `CORS_ORIGINS` | `http://localhost:3000` | Comma-separated origins allowed to call the API. |
| `CORS_ALLOW_VERCEL_PREVIEWS` | unset | `1` also allows `https://*.vercel.app`. |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Gemini model for LLM calls. |
| `LLM_RATE_LIMIT` | `30` | LLM requests per IP per 10 minutes. |
| `PORT` | `7860` | Port uvicorn listens on. Hugging Face and Render both use this. |

The image sets `CVSYNC_LLM_CACHE=/tmp/cvsync/llm-cache`, so cached LLM replies (which contain resume text) are
lost on every restart. Uploaded PDFs are written to a temporary file and deleted when the request ends.
