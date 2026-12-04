import os
import sys
import types

import pytest
import torch

os.environ["CVSYNC_SKIP_WARMUP"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

import api.main as api_main  # noqa: E402
from src import llm  # noqa: E402
from src.llm import FakeLLM, LLMError  # noqa: E402
from src.matching import matcher  # noqa: E402
from src.schemas import (  # noqa: E402
    CoverLetter, FitReport, MarketGapReport, RankedJob, Resume, TailorResult, TailoredBullet, Job,
)

RESUME_TEXT = """Jordan Lee
jordan@example.com

Skills
Python, Docker, SQL

Experience
- Built a REST API in Python serving 2,000 daily requests
- Containerized services with Docker
"""

RESUME = {
    "text": RESUME_TEXT,
    "sections": {"skills": "Python, Docker, SQL"},
    "skills_all": ["Python", "Docker", "SQL"],
    "skills_section": ["Python"],
    "lines": [{"id": "L1", "text": "Built a REST API in Python", "section": "experience"}],
}
JOB = {"id": "7", "title": "Backend Eng/Dev: Platform", "company": "Acme", "text": "Python Kubernetes",
       "skills": ["Python", "Kubernetes"], "source": "text"}
FIT = {"job_id": "7", "requirements": [], "judgments": [], "fit_score": 0.5, "must_have_gaps": 0,
       "method": "fallback_hybrid"}


class FakeSemantic:
    def encode_many(self, texts, batch_size=32):
        return [torch.zeros(3) for _ in texts]

    def compute_similarity_score(self, a, b):
        return 0.5


class IntakeError(ValueError):
    pass


def install(monkeypatch, name, **attrs):
    mod = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(mod, k, v)
    monkeypatch.setitem(sys.modules, name, mod)
    parent, _, child = name.rpartition(".")
    if parent in sys.modules:
        monkeypatch.setattr(sys.modules[parent], child, mod, raising=False)
    return mod


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    api_main.reset_rate_limits()
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("LLM_RATE_LIMIT", raising=False)
    llm.set_llm(None)
    yield
    llm.set_llm(None)


@pytest.fixture
def client():
    return TestClient(api_main.app)


def test_health(client):
    r = client.get("/health")
    assert r.json() == {"status": "ok", "llm": False, "version": "2.0.0"}


def test_resume_upload_txt(client):
    r = client.post("/resume", files={"file": ("cv.txt", RESUME_TEXT.encode(), "text/plain")})
    assert r.status_code == 200
    resume = Resume.model_validate(r.json())
    assert "Python" in resume.skills_all
    assert resume.lines


def test_resume_json(client):
    r = client.post("/resume", json={"text": RESUME_TEXT})
    assert r.status_code == 200
    Resume.model_validate(r.json())


def test_resume_bad_extension(client):
    r = client.post("/resume", files={"file": ("cv.docx", b"x", "application/octet-stream")})
    assert r.status_code == 422
    assert "detail" in r.json()


def test_resume_too_large(client):
    r = client.post("/resume", files={"file": ("cv.txt", b"a" * (5 * 1024 * 1024 + 10), "text/plain")})
    assert r.status_code == 413


def test_body_too_large(client):
    r = client.post("/resume", content=b"a" * (6 * 1024 * 1024 + 10), headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_resume_json_too_long(client):
    r = client.post("/resume", json={"text": "a" * 200_001})
    assert r.status_code == 422


def test_jobs_import_success(client, monkeypatch):
    install(monkeypatch, "src.intake", IntakeError=IntakeError,
            import_jobs=lambda url=None, text=None: ([Job(**JOB)], 2))
    r = client.post("/jobs/import", json={"text": "some posting"})
    assert r.status_code == 200
    assert r.json()["skipped"] == 2
    Job.model_validate(r.json()["jobs"][0])


def test_jobs_import_intake_error(client, monkeypatch):
    def boom(url=None, text=None):
        raise IntakeError("That page has no job posting.")

    install(monkeypatch, "src.intake", IntakeError=IntakeError, import_jobs=boom)
    r = client.post("/jobs/import", json={"url": "https://x.test"})
    assert r.status_code == 422
    assert r.json() == {"detail": "That page has no job posting."}


def test_rank(client, monkeypatch):
    monkeypatch.setattr(matcher, "get_semantic_matcher", lambda: FakeSemantic())
    jobs = [JOB, {**JOB, "id": "8", "title": "Py", "skills": ["Python"]}]
    r = client.post("/rank", json={"resume": RESUME, "jobs": jobs})
    assert r.status_code == 200
    ranked = [RankedJob.model_validate(x) for x in r.json()["ranked"]]
    assert ranked[0].job_id == "8"


def test_rank_too_many_jobs(client):
    r = client.post("/rank", json={"resume": RESUME, "jobs": [JOB] * 51})
    assert r.status_code == 422


def test_fit_report_without_key(client, monkeypatch):
    install(monkeypatch, "src.requirements", build_fit_report=lambda resume, job: FitReport(**FIT))
    r = client.post("/fit-report", json={"resume": RESUME, "job": JOB})
    assert r.status_code == 200
    assert FitReport.model_validate(r.json()).method == "fallback_hybrid"


BULLET = {"id": "T1", "source_line_ids": ["L1"], "original": "o", "rewritten": "r"}


def test_tailor_503_without_key(client):
    r = client.post("/tailor", json={"resume": RESUME, "job": JOB})
    assert r.status_code == 503
    assert r.json()["code"] == "llm_unavailable"
    assert r.json()["detail"]


def test_tailor_success(client, monkeypatch):
    llm.set_llm(FakeLLM(lambda p, s: {}))
    seen = {}

    def fake_tailor(resume, job, fit_report):
        seen["fit"] = fit_report
        return TailorResult(job_id=job["id"], bullets=[TailoredBullet(**BULLET)])

    install(monkeypatch, "src.generation.tailor", tailor_resume=fake_tailor)
    r = client.post("/tailor", json={"resume": RESUME, "job": JOB, "fit_report": FIT})
    assert r.status_code == 200
    assert TailorResult.model_validate(r.json()).bullets[0].id == "T1"
    assert seen["fit"].job_id == "7"


def test_llm_error_maps_to_503(client, monkeypatch):
    llm.set_llm(FakeLLM(lambda p, s: {}))

    def fail(resume, job, fit_report):
        raise LLMError("boom")

    install(monkeypatch, "src.generation.cover_letter", generate_grounded_cover_letter=fail)
    r = client.post("/cover-letter", json={"resume": RESUME, "job": JOB})
    assert r.status_code == 503
    assert r.json()["code"] == "llm_unavailable"


def test_cover_letter_success(client, monkeypatch):
    llm.set_llm(FakeLLM(lambda p, s: {}))
    install(monkeypatch, "src.generation.cover_letter",
            generate_grounded_cover_letter=lambda resume, job, fit_report: CoverLetter(job_id=job["id"], text="Dear"))
    r = client.post("/cover-letter", json={"resume": RESUME, "job": JOB, "fit_report": None})
    assert r.status_code == 200
    assert CoverLetter.model_validate(r.json()).text == "Dear"


def test_market_gaps(client, monkeypatch):
    install(monkeypatch, "src.learning.market_gaps",
            compute_market_gaps=lambda resume, jobs, fit_reports, threshold: MarketGapReport(
                threshold=threshold, gaps=[], method="skills_only"))
    r = client.post("/market-gaps", json={"resume": RESUME, "jobs": [JOB], "fit_reports": [FIT]})
    assert r.status_code == 200
    assert MarketGapReport.model_validate(r.json()).threshold == 0.7
    r = client.post("/market-gaps", json={"resume": RESUME, "jobs": [JOB] * 51})
    assert r.status_code == 422


def test_exports(client, monkeypatch):
    install(
        monkeypatch, "src.generation.resume_export",
        resume_to_docx=lambda resume, accepted: b"DOCX",
        resume_to_pdf=lambda resume, accepted: b"%PDF",
        cover_letter_to_docx=lambda text, title, company: b"CLDOCX",
    )
    install(monkeypatch, "src.generation.pdf_export",
            cover_letter_to_pdf=lambda text, title, company: b"%PDF-cl")
    body = {"resume": RESUME, "accepted_bullets": [BULLET]}

    r = client.post("/export/resume?format=docx", json=body)
    assert r.content == b"DOCX"
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert r.headers["content-disposition"].startswith('attachment; filename="')

    r = client.post("/export/resume?format=pdf", json=body)
    assert r.content == b"%PDF" and r.headers["content-type"] == "application/pdf"

    r = client.post("/export/resume?format=odt", json=body)
    assert r.status_code == 422

    cl = {"text": "Hello", "job": JOB}
    r = client.post("/export/cover-letter?format=docx", json=cl)
    assert r.content == b"CLDOCX"
    disp = r.headers["content-disposition"]
    assert disp == 'attachment; filename="cover_letter_Acme_Backend_Eng_Dev_Platform.docx"'

    r = client.post("/export/cover-letter?format=pdf", json=cl)
    assert r.content == b"%PDF-cl" and r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].endswith('.pdf"')


def test_rate_limit(client, monkeypatch):
    monkeypatch.setenv("LLM_RATE_LIMIT", "2")
    install(monkeypatch, "src.requirements", build_fit_report=lambda resume, job: FitReport(**FIT))
    body = {"resume": RESUME, "job": JOB}
    assert client.post("/fit-report", json=body).status_code == 200
    assert client.post("/fit-report", json=body).status_code == 200
    r = client.post("/fit-report", json=body)
    assert r.status_code == 429
    assert "detail" in r.json()
    # a different client (X-Forwarded-For first hop) has its own bucket
    assert client.post("/fit-report", json=body, headers={"X-Forwarded-For": "9.9.9.9, 1.1.1.1"}).status_code == 200


def test_cors_allowed_origin(client):
    r = client.get("/health", headers={"Origin": "http://localhost:3000"})
    assert r.headers["access-control-allow-origin"] == "http://localhost:3000"
    r = client.get("/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in r.headers
