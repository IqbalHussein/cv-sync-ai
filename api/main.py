"""CVSyncAI 2.0 FastAPI app. See api/CONTRACT.md."""
import os
import re
import tempfile
import threading
import time
from contextlib import asynccontextmanager

import logging

from dotenv import load_dotenv

load_dotenv()  # local dev: read GEMINI_API_KEY etc. from .env; no-op in production
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from api.models import (
    MAX_RESUME_CHARS, CoverLetterRequest, ExportCoverLetterRequest, ExportResumeRequest,
    FitReportRequest, HealthResponse, JobsImportRequest, JobsImportResponse, MarketGapsRequest,
    RankRequest, RankResponse, ResumeTextRequest, TailorRequest,
)
from src.llm import LLMError, llm_available
from src.schemas import CoverLetter, FitReport, MarketGapReport, RankedJob, Resume, TailorResult

VERSION = "2.0.0"
MAX_BODY_BYTES = 6 * 1024 * 1024
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_JOBS = 50


# ---------------------------------------------------------------- warm-up

def _warm_up() -> None:
    try:
        from src.parsing.skills_extraction import _get_nlp
        _get_nlp()
        from src.matching.semantic import get_semantic_matcher
        get_semantic_matcher()
    except Exception as e:  # warm-up is best effort
        print(f"warm-up failed: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    if os.environ.get("CVSYNC_SKIP_WARMUP") != "1":
        threading.Thread(target=_warm_up, daemon=True).start()
    yield


app = FastAPI(title="CVSyncAI", version=VERSION, lifespan=lifespan)

# ---------------------------------------------------------------- CORS

_origins = [o.strip() for o in os.environ.get("CORS_ORIGINS", "http://localhost:3000").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_origin_regex=r"https://.*\.vercel\.app" if os.environ.get("CORS_ALLOW_VERCEL_PREVIEWS") == "1" else None,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)


# ---------------------------------------------------------------- body size guard

@app.middleware("http")
async def limit_body_size(request: Request, call_next):
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > MAX_BODY_BYTES:
        return JSONResponse({"detail": "Request body too large (limit 6 MB)."}, status_code=413)
    return await call_next(request)


# ---------------------------------------------------------------- errors

class LLMUnavailable(Exception):
    pass


logger = logging.getLogger("cvsync.api")

LLM_MSG = "The AI service is not configured or is unavailable right now. Try again later."


@app.exception_handler(LLMUnavailable)
async def _llm_unavailable_handler(request: Request, exc: LLMUnavailable):
    return JSONResponse({"detail": str(exc) or LLM_MSG, "code": "llm_unavailable"}, status_code=503)


@app.exception_handler(LLMError)
async def _llm_error_handler(request: Request, exc: LLMError):
    # Log the provider error server-side; don't echo provider internals to clients.
    logger.warning("LLM call failed on %s: %s", request.url.path, exc)
    return JSONResponse({"detail": LLM_MSG, "code": "llm_unavailable"}, status_code=503)


def require_llm() -> None:
    if not llm_available():
        raise LLMUnavailable(LLM_MSG)


# ---------------------------------------------------------------- rate limiting

_buckets: dict[str, tuple[float, float]] = {}  # ip -> (tokens, last_ts)
_buckets_lock = threading.Lock()
RATE_WINDOW_SECONDS = 600.0


def reset_rate_limits() -> None:
    with _buckets_lock:
        _buckets.clear()


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def rate_limit(request: Request) -> None:
    try:
        capacity = float(os.environ.get("LLM_RATE_LIMIT", "60"))
    except ValueError:
        capacity = 30.0
    ip = _client_ip(request)
    now = time.monotonic()
    with _buckets_lock:
        tokens, last = _buckets.get(ip, (capacity, now))
        tokens = min(capacity, tokens + (now - last) * capacity / RATE_WINDOW_SECONDS)
        if tokens < 1:
            _buckets[ip] = (tokens, now)
            raise HTTPException(status_code=429, detail="Too many requests. Please wait a few minutes and try again.")
        _buckets[ip] = (tokens - 1, now)


# ---------------------------------------------------------------- helpers

def _safe_filename(*parts: str, ext: str) -> str:
    base = "_".join(p for p in parts if p)
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._-")[:60] or "document"
    return f"{base}.{ext}"


def _attachment(data: bytes, media_type: str, filename: str) -> Response:
    return Response(
        content=data,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PDF = "application/pdf"


def _check_job_count(jobs: list) -> None:
    if len(jobs) > MAX_JOBS:
        raise HTTPException(status_code=422, detail=f"Too many jobs (maximum {MAX_JOBS}).")


def _parse_resume_text(text: str) -> Resume:
    from src.parsing.resume_parser import parse_resume_text
    if not text.strip():
        raise HTTPException(status_code=422, detail="The resume is empty.")
    return Resume.model_validate(parse_resume_text(text))


def _parse_resume_file(data: bytes, suffix: str) -> Resume:
    if suffix == ".txt":
        return _parse_resume_text(data.decode("utf-8", errors="replace"))
    from src.parsing.resume_parser import parse_resume_from_file
    fd, path = tempfile.mkstemp(suffix=".pdf")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        try:
            parsed = parse_resume_from_file(path)
        except Exception:
            raise HTTPException(status_code=422, detail="Could not read this PDF. Try a text-based PDF or a .txt file.")
    finally:
        if os.path.exists(path):
            os.remove(path)
    if not (parsed.get("text") or "").strip():
        raise HTTPException(status_code=422, detail="No text found in this PDF (scanned images are not supported).")
    return Resume.model_validate(parsed)


# ---------------------------------------------------------------- endpoints

@app.get("/health", response_model=HealthResponse)
def health():
    return {"status": "ok", "llm": llm_available(), "version": VERSION}


@app.post("/resume", response_model=Resume)
async def upload_resume(request: Request):
    ctype = request.headers.get("content-type", "").lower()
    if ctype.startswith("multipart/form-data"):
        form = await request.form()
        upload = form.get("file")
        if upload is None or not hasattr(upload, "read"):
            raise HTTPException(status_code=422, detail="Missing 'file' field.")
        name = (getattr(upload, "filename", "") or "").lower()
        suffix = os.path.splitext(name)[1]
        if suffix not in (".pdf", ".txt"):
            raise HTTPException(status_code=422, detail="Unsupported file type. Upload a .pdf or .txt resume.")
        data = await upload.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="File too large (limit 5 MB).")
        return await run_in_threadpool(_parse_resume_file, data, suffix)
    if ctype.startswith("application/json"):
        try:
            body = ResumeTextRequest.model_validate(await request.json())
        except Exception:
            raise HTTPException(
                status_code=422,
                detail=f"Body must be JSON {{\"text\": str}} (max {MAX_RESUME_CHARS} characters).",
            )
        return await run_in_threadpool(_parse_resume_text, body.text)
    raise HTTPException(status_code=415, detail="Send multipart 'file' or JSON {\"text\": ...}.")


@app.post("/jobs/import", response_model=JobsImportResponse)
def import_jobs_endpoint(body: JobsImportRequest):
    from src import intake
    try:
        jobs, skipped = intake.import_jobs(url=body.url, text=body.text)
    except intake.IntakeError as e:
        raise HTTPException(status_code=422, detail=str(e))
    return {"jobs": jobs, "skipped": skipped}


@app.post("/rank", response_model=RankResponse)
def rank(body: RankRequest):
    _check_job_count(body.jobs)
    from src.matching.matcher import match_resume_to_jobs
    jobs = [j.model_dump() for j in body.jobs]
    matches = match_resume_to_jobs(jobs, body.resume.skills_all, resume_data=body.resume.model_dump())
    ranked = [
        RankedJob(
            job_id=str(m["job_id"]),
            title=m.get("title", ""),
            company=m.get("company", ""),
            final_score=m["final_score"],
            score=m["score"],
            semantic_score=m.get("semantic_score", 0.0),
            matched_skills=m.get("matched_skills", []),
            missing_skills=m.get("missing_skills", []),
        )
        for m in matches
    ]
    return {"ranked": ranked}


@app.post("/fit-report", response_model=FitReport, dependencies=[Depends(rate_limit)])
def fit_report(body: FitReportRequest):
    from src.requirements import build_fit_report
    return build_fit_report(body.resume.model_dump(), body.job.model_dump())


@app.post("/tailor", response_model=TailorResult, dependencies=[Depends(rate_limit)])
def tailor(body: TailorRequest):
    require_llm()
    from src.generation.tailor import tailor_resume
    return tailor_resume(body.resume.model_dump(), body.job.model_dump(), body.fit_report)


@app.post("/cover-letter", response_model=CoverLetter, dependencies=[Depends(rate_limit)])
def cover_letter(body: CoverLetterRequest):
    require_llm()
    from src.generation.cover_letter import generate_grounded_cover_letter
    return generate_grounded_cover_letter(body.resume.model_dump(), body.job.model_dump(), body.fit_report)


@app.post("/market-gaps", response_model=MarketGapReport)
def market_gaps(body: MarketGapsRequest):
    _check_job_count(body.jobs)
    from src.learning.market_gaps import compute_market_gaps
    return compute_market_gaps(
        body.resume.model_dump(), [j.model_dump() for j in body.jobs], body.fit_reports, body.threshold
    )


@app.post("/export/resume")
def export_resume(body: ExportResumeRequest, format: str = Query("docx", pattern="^(docx|pdf)$")):
    from src.generation import resume_export
    resume = body.resume.model_dump()
    if format == "pdf":
        data = resume_export.resume_to_pdf(resume, body.accepted_bullets)
        return _attachment(data, PDF, _safe_filename("resume", ext="pdf"))
    data = resume_export.resume_to_docx(resume, body.accepted_bullets)
    return _attachment(data, DOCX, _safe_filename("resume", ext="docx"))


@app.post("/export/cover-letter")
def export_cover_letter(body: ExportCoverLetterRequest, format: str = Query("docx", pattern="^(docx|pdf)$")):
    name = _safe_filename("cover_letter", body.job.company, body.job.title, ext=format)
    if format == "pdf":
        from src.generation.pdf_export import cover_letter_to_pdf
        return _attachment(cover_letter_to_pdf(body.text, body.job.title, body.job.company), PDF, name)
    from src.generation import resume_export
    return _attachment(resume_export.cover_letter_to_docx(body.text, body.job.title, body.job.company), DOCX, name)
