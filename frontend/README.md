# CVSyncAI 2.0 frontend

Next.js (App Router, TypeScript), Tailwind CSS v4, Radix primitives (tabs, tooltip, dialog).
Design brief: `DESIGN.md`. API contract: `../api/CONTRACT.md`. Types mirror `../src/schemas.py` in `lib/types.ts`.

## Run in fixture mode (no backend)

```bash
npm install
npm run dev          # .env.development sets NEXT_PUBLIC_USE_FIXTURES=1
```

Fixture mode returns the JSON in `fixtures/` after about 400 ms of simulated latency
(fit report, tailor and cover letter are slower, to show loading states). `/fit-report`, `/tailor`
and `/cover-letter` return the fixture with `job_id` swapped to the requested job. Export downloads are
disabled ("Needs the API").

For a production build in fixture mode, the flag is inlined at build time:

```bash
NEXT_PUBLIC_USE_FIXTURES=1 npm run build && npm run start
```

## Run against the API

```bash
NEXT_PUBLIC_USE_FIXTURES=0 NEXT_PUBLIC_API_URL=http://localhost:8000 npm run dev
```

(or put these in `.env.local`). Error bodies `{detail, code}` are shown as readable messages;
`code: "llm_unavailable"` shows the "AI features are off on this server" message.

## Deploy to Vercel

Import the repository in Vercel and set **Root Directory** to `frontend`. Next.js needs no `vercel.json`;
Vercel detects the framework and runs `npm run build`.

Set these environment variables for the Production environment (and Preview, if you want previews to
use the API):

| Variable | Value | Notes |
|---|---|---|
| `NEXT_PUBLIC_USE_FIXTURES` | `0` | Use the live API instead of the bundled fixtures. |
| `NEXT_PUBLIC_API_URL` | `https://<api host>` | No trailing slash, e.g. the Hugging Face Space or Render URL from `deploy/huggingface/README.md`. |

`NEXT_PUBLIC_*` values are inlined at build time, so change them in Vercel and redeploy. On the API side,
`CORS_ORIGINS` must include your Vercel origin (`https://<project>.vercel.app`), or the browser will block
every request. Use `CORS_ALLOW_VERCEL_PREVIEWS=1` on the API if you want preview deployments to work too.

## Where things are

- `lib/api.ts`: typed client, one function per endpoint, plus the fixture switch.
- `lib/store.ts`: client state persisted to `localStorage` (resume, jobs, rankings, fit reports, tailor results and
  accept/reject decisions, cover letters). "Clear all my data" is on the My resume page. Nothing is stored on the server.
- `components/ResumeSheet.tsx`: the typeset resume and the highlighter sweep (CSS `background-size`, off under `prefers-reduced-motion`).
- `components/FitView.tsx`, `TailorView.tsx`, `CoverView.tsx`: the three job tabs. `Strip.tsx`: the requirement strip.
- `app/`: `/` jobs, `/jobs/[id]`, `/learn`, `/resume`. Onboarding shows whenever there is no resume.

## Checks

```bash
npm run lint
NEXT_PUBLIC_USE_FIXTURES=1 npm run build && npm run start -- -p 3123   # in one terminal
BASE_URL=http://localhost:3123 npm run smoke                             # in another
```

The smoke script drives the whole flow with Playwright (preinstalled; it falls back to the global install)
and writes screenshots to `screenshots/` (gitignored) at 1440x900 and 390x844, light and dark.
