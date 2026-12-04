"""
Shared data contracts for CVSyncAI 2.0.

Every module (scoring, tailoring, intake, market gaps, the API and the
frontend fixtures) exchanges these models, so changes here are contract
changes: update api/openapi.json and frontend/fixtures/ alongside.
"""
from typing import Literal, Optional

from pydantic import BaseModel, Field


class ResumeLine(BaseModel):
    """One logical resume line (a bullet with its wrapped continuations, or a plain line)."""
    id: str = Field(description="Stable citation id, 'L1', 'L2', ...")
    text: str
    section: str = Field(description="Canonical section from resume_parser, e.g. 'experience'; 'header' before the first heading")


class Resume(BaseModel):
    text: str
    sections: dict[str, str]
    skills_all: list[str]
    skills_section: list[str] = []
    lines: list[ResumeLine] = []


class Job(BaseModel):
    id: str
    title: str
    company: str
    text: str
    skills: list[str] = []
    url: Optional[str] = None
    location: Optional[str] = None
    source: Literal["greenhouse", "lever", "ashby", "url", "text", "file"] = "text"


RequirementKind = Literal["must", "nice"]
RequirementCategory = Literal["skill", "years", "degree", "cert", "location", "other"]
JudgmentStatus = Literal["met", "partial", "gap"]


class Requirement(BaseModel):
    id: str = Field(description="'R1', 'R2', ... unique within a job")
    text: str = Field(description="The requirement as a short standalone statement")
    kind: RequirementKind
    category: RequirementCategory
    skills: list[str] = Field(default=[], description="Canonical skill names from ALL_SKILLS this requirement needs")


class RequirementJudgment(BaseModel):
    requirement_id: str
    status: JudgmentStatus
    resume_line_ids: list[str] = Field(default=[], description="Citations into Resume.lines; empty for a gap")
    reason: str


class FitReport(BaseModel):
    job_id: str
    requirements: list[Requirement]
    judgments: list[RequirementJudgment]
    fit_score: float = Field(ge=0.0, le=1.0)
    must_have_gaps: int
    method: Literal["requirements", "fallback_hybrid"] = "requirements"


class RankedJob(BaseModel):
    """Fast first-pass ranking from the existing hybrid matcher."""
    job_id: str
    title: str
    company: str
    final_score: float
    score: float
    semantic_score: float
    matched_skills: list[str]
    missing_skills: list[str]


FlagKind = Literal["unsupported_number", "unsupported_entity", "unsupported_skill", "invalid_citation"]


class GroundingFlag(BaseModel):
    kind: FlagKind
    text: str = Field(description="The offending span in the generated text")
    message: str


class TailoredBullet(BaseModel):
    id: str = Field(description="'T1', 'T2', ...")
    source_line_ids: list[str]
    original: str = Field(description="Concatenated text of the cited source lines")
    rewritten: str
    requirement_ids: list[str] = []
    flags: list[GroundingFlag] = []


class TailorResult(BaseModel):
    job_id: str
    bullets: list[TailoredBullet]
    dropped: int = Field(0, description="Bullets dropped for citing lines that don't exist")


class CoverLetter(BaseModel):
    job_id: str
    text: str
    flags: list[GroundingFlag] = []


class LearningResource(BaseModel):
    skill: str
    title: str
    url: str
    type: str


class MarketGap(BaseModel):
    skill: str
    jobs_missing: int = Field(description="Saved jobs that need this skill and the resume lacks it")
    jobs_unlocked: int = Field(description="Jobs that would cross the fit threshold if the skill were met")
    total_score_gain: float
    job_ids: list[str] = []
    resources: list[LearningResource] = []


class MarketGapReport(BaseModel):
    threshold: float
    gaps: list[MarketGap]
    method: Literal["requirements", "skills_only"]
