import type {
  CoverLetter,
  FitReport,
  HealthResponse,
  Job,
  JobsImportResponse,
  MarketGapReport,
  RankedJob,
  Resume,
  TailorResult,
  TailoredBullet,
} from "./types";
import healthFx from "../fixtures/health.json";
import resumeFx from "../fixtures/resume.json";
import jobsFx from "../fixtures/jobs-import.json";
import rankFx from "../fixtures/rank.json";
import fitFx from "../fixtures/fit-report.json";
import tailorFx from "../fixtures/tailor.json";
import coverFx from "../fixtures/cover-letter.json";
import gapsFx from "../fixtures/market-gaps.json";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "").replace(/\/$/, "");
export const USE_FIXTURES = process.env.NEXT_PUBLIC_USE_FIXTURES === "1";

export const LLM_OFF = "This needs AI, which isn't set up on this server yet. Your fit score and Learn next still work.";

export class ApiError extends Error {
  code?: string;
  status: number;
  constructor(message: string, status: number, code?: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
  get llmUnavailable() {
    return this.code === "llm_unavailable";
  }
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const clone = <T,>(x: unknown): T => JSON.parse(JSON.stringify(x)) as T;

async function fixture<T>(data: unknown, ms = 400): Promise<T> {
  await sleep(ms);
  return clone<T>(data);
}

function hash(s: string): number {
  let h = 0;
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) | 0;
  return h;
}

function readableDetail(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length) {
    const first = detail[0] as { msg?: string };
    if (first?.msg) return first.msg;
  }
  return "Something went wrong on the server. Try again in a moment.";
}

async function request(path: string, init: RequestInit): Promise<Response> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, init);
  } catch {
    throw new ApiError("Can't reach the CVSyncAI server. Check your connection and try again.", 0, "network");
  }
  if (!res.ok) {
    let detail: unknown;
    let code: string | undefined;
    try {
      const body = await res.json();
      detail = body.detail;
      code = body.code;
    } catch {
      /* non-JSON error body */
    }
    if (code === "llm_unavailable") {
      throw new ApiError(LLM_OFF, res.status, code);
    }
    if (res.status === 429) {
      throw new ApiError("Too many AI requests from this browser. Try again in a few minutes.", 429, code);
    }
    throw new ApiError(readableDetail(detail), res.status, code);
  }
  return res;
}

async function postJson<T>(path: string, body: unknown): Promise<T> {
  const res = await request(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return (await res.json()) as T;
}

export function health(): Promise<HealthResponse> {
  if (USE_FIXTURES) {
    const llm = process.env.NEXT_PUBLIC_FIXTURE_LLM !== "0"; // dev-only toggle to preview a server without AI
    return fixture({ ...healthFx, llm }, 100);
  }
  return request("/health", { method: "GET" }).then((r) => r.json());
}

export async function parseResume(input: { file: File } | { text: string }): Promise<Resume> {
  if (USE_FIXTURES) return fixture<Resume>(resumeFx);
  if ("file" in input) {
    const fd = new FormData();
    fd.append("file", input.file);
    const res = await request("/resume", { method: "POST", body: fd });
    return (await res.json()) as Resume;
  }
  return postJson<Resume>("/resume", { text: input.text });
}

export async function importJobs(input: { url: string } | { text: string }): Promise<JobsImportResponse> {
  if (USE_FIXTURES) {
    await sleep(400);
    const data = clone<JobsImportResponse>(jobsFx);
    if ("url" in input) {
      // Fixture mode: a link to a single posting yields one job, a board link yields all.
      const single = /\/\d{3,}|\/[0-9a-f]{4}$/i.test(input.url);
      return single ? { jobs: [data.jobs[0]], skipped: 0 } : data;
    }
    const lines = input.text.trim().split("\n").map((l) => l.trim()).filter(Boolean);
    const job = data.jobs[0];
    if (lines.length > 1) {
      job.title = lines[0].slice(0, 80);
      job.company = lines[1].length < 60 ? lines[1] : job.company;
      job.id = `txt-${Math.abs(hash(input.text)).toString(36)}`;
      job.text = input.text;
      job.source = "text";
      job.url = null;
    }
    return { jobs: [job], skipped: 0 };
  }
  return postJson<JobsImportResponse>("/jobs/import", input);
}

export async function rank(resume: Resume, jobs: Job[]): Promise<RankedJob[]> {
  if (USE_FIXTURES) {
    await sleep(400);
    const known = new Map((rankFx.ranked as RankedJob[]).map((r) => [r.job_id, r]));
    return jobs
      .map((j) => {
        const hit = known.get(j.id);
        if (hit) return clone<RankedJob>(hit);
        const s = 0.35 + (Math.abs(hash(j.id)) % 40) / 100;
        return {
          job_id: j.id,
          title: j.title,
          company: j.company,
          final_score: s,
          score: s,
          semantic_score: s,
          matched_skills: [],
          missing_skills: [],
        } satisfies RankedJob;
      })
      .sort((a, b) => b.final_score - a.final_score);
  }
  const r = await postJson<{ ranked: RankedJob[] }>("/rank", { resume, jobs });
  return r.ranked;
}

export async function fitReport(resume: Resume, job: Job): Promise<FitReport> {
  if (USE_FIXTURES) {
    const r = await fixture<FitReport>(fitFx, 900);
    r.job_id = job.id;
    return r;
  }
  return postJson<FitReport>("/fit-report", { resume, job });
}

export async function tailor(resume: Resume, job: Job, report: FitReport | null): Promise<TailorResult> {
  if (USE_FIXTURES) {
    const r = await fixture<TailorResult>(tailorFx, 1200);
    r.job_id = job.id;
    return r;
  }
  return postJson<TailorResult>("/tailor", { resume, job, fit_report: report });
}

export async function coverLetter(resume: Resume, job: Job, report: FitReport | null): Promise<CoverLetter> {
  if (USE_FIXTURES) {
    const r = await fixture<CoverLetter>(coverFx, 1200);
    r.job_id = job.id;
    return r;
  }
  return postJson<CoverLetter>("/cover-letter", { resume, job, fit_report: report });
}

export async function marketGaps(
  resume: Resume,
  jobs: Job[],
  fitReports: FitReport[],
  threshold = 0.7,
): Promise<MarketGapReport> {
  if (USE_FIXTURES) {
    const r = await fixture<MarketGapReport>(gapsFx, 600);
    if (fitReports.length === 0) {
      // Like the real API: with no requirement-level reports it ranks by skills only.
      r.method = "skills_only";
      r.gaps = r.gaps.map((g) => ({ ...g, jobs_unlocked: 0, total_score_gain: 0 }));
    }
    return r;
  }
  return postJson<MarketGapReport>("/market-gaps", { resume, jobs, fit_reports: fitReports, threshold });
}

async function download(path: string, body: unknown, filename: string): Promise<void> {
  if (USE_FIXTURES) throw new ApiError("Exports need the API.", 0, "fixtures");
  const res = await request(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

export function exportResume(resume: Resume, accepted: TailoredBullet[], format: "docx" | "pdf"): Promise<void> {
  return download(`/export/resume?format=${format}`, { resume, accepted_bullets: accepted }, `resume-tailored.${format}`);
}

export function exportCoverLetter(text: string, job: Job, format: "docx" | "pdf"): Promise<void> {
  return download(`/export/cover-letter?format=${format}`, { text, job }, `cover-letter.${format}`);
}
