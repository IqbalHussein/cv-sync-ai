"""Request/response models for the CVSyncAI API (domain models live in src.schemas)."""
from typing import Optional

from pydantic import BaseModel, Field, model_validator

from src.schemas import FitReport, Job, RankedJob, Resume, TailoredBullet

MAX_RESUME_CHARS = 200_000


class ResumeTextRequest(BaseModel):
    text: str = Field(max_length=MAX_RESUME_CHARS)


class JobsImportRequest(BaseModel):
    url: Optional[str] = None
    text: Optional[str] = Field(default=None, max_length=MAX_RESUME_CHARS * 5)

    @model_validator(mode="after")
    def _one_of(self):
        if bool(self.url) == bool(self.text):
            raise ValueError("Provide exactly one of 'url' or 'text'.")
        return self


class JobsImportResponse(BaseModel):
    jobs: list[Job]
    skipped: int = 0


class RankRequest(BaseModel):
    resume: Resume
    jobs: list[Job]


class RankResponse(BaseModel):
    ranked: list[RankedJob]


class FitReportRequest(BaseModel):
    resume: Resume
    job: Job


class TailorRequest(BaseModel):
    resume: Resume
    job: Job
    fit_report: Optional[FitReport] = None


class CoverLetterRequest(TailorRequest):
    pass


class MarketGapsRequest(BaseModel):
    resume: Resume
    jobs: list[Job]
    fit_reports: list[FitReport] = []
    threshold: float = Field(0.7, ge=0.0, le=1.0)


class ExportResumeRequest(BaseModel):
    resume: Resume
    accepted_bullets: list[TailoredBullet] = []


class ExportCoverLetterRequest(BaseModel):
    text: str
    job: Job


class HealthResponse(BaseModel):
    status: str
    llm: bool
    version: str
