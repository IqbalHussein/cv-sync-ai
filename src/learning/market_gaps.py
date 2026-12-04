"""
"What should I learn?" market gaps across saved jobs.

Two methods:
- "requirements" (preferred): uses FitReports. For each candidate skill (a
  skill on a gap/partial requirement that the resume lacks), flip the open
  requirements that this skill alone would satisfy to "met", re-score the
  job, and record which jobs cross the fit threshold.
- "skills_only" (fallback when no usable report exists): counts how many
  saved jobs list each skill the resume lacks.
"""
from src.learning.pathways import RESOURCE_CATALOG
from src.requirements.score import score_requirements
from src.schemas import (
    FitReport,
    LearningResource,
    MarketGap,
    MarketGapReport,
)

OPEN_STATUSES = ("gap", "partial")


def _resume_skill_keys(resume: dict) -> set[str]:
    return {s.lower() for s in resume.get("skills_all", [])}


def _resources_for(skill: str) -> list[LearningResource]:
    return [
        LearningResource(skill=skill, title=e["title"], url=e["url"], type=e["type"])
        for e in RESOURCE_CATALOG.get(skill, [])
    ]


def _usable_reports(fit_reports: list[FitReport] | None) -> list[FitReport]:
    return [r for r in (fit_reports or []) if r.method == "requirements" and r.requirements]


def _candidate_skills(report: FitReport, resume_keys: set[str]) -> set[str]:
    """Skills missing from the resume that sit on a gap/partial requirement."""
    status_by_req = {j.requirement_id: j.status for j in report.judgments}
    skills = set()
    for req in report.requirements:
        if status_by_req.get(req.id) not in OPEN_STATUSES:
            continue
        for skill in req.skills:
            if skill.lower() not in resume_keys:
                skills.add(skill)
    return skills


def _flip_for_skill(report: FitReport, skill: str, resume_keys: set[str]) -> list:
    """
    Judgments with every open requirement that `skill` alone would satisfy
    set to "met". A requirement is flipped only if all of its other skills
    are already on the resume.
    """
    req_by_id = {r.id: r for r in report.requirements}
    flipped = []
    for j in report.judgments:
        req = req_by_id.get(j.requirement_id)
        if (
            j.status in OPEN_STATUSES
            and req is not None
            and skill in req.skills
            and all(s == skill or s.lower() in resume_keys for s in req.skills)
        ):
            flipped.append(j.model_copy(update={"status": "met"}))
        else:
            flipped.append(j)
    return flipped


def _requirement_gaps(
    resume_keys: set[str],
    jobs: list[dict],
    reports: list[FitReport],
    threshold: float,
) -> list[MarketGap]:
    reports_by_id = {str(r.job_id): r for r in reports}
    per_skill: dict[str, dict] = {}
    seen_jobs: set[str] = set()

    for job in jobs:
        job_id = str(job["id"])
        report = reports_by_id.get(job_id)
        if report is None or job_id in seen_jobs:
            continue
        seen_jobs.add(job_id)

        old, _ = score_requirements(report.requirements, report.judgments)
        for skill in sorted(_candidate_skills(report, resume_keys)):
            new, _ = score_requirements(
                report.requirements, _flip_for_skill(report, skill, resume_keys)
            )
            entry = per_skill.setdefault(skill, {"job_ids": [], "unlocked": 0, "gain": 0.0})
            entry["job_ids"].append(job_id)
            entry["gain"] += new - old
            if old < threshold <= new:
                entry["unlocked"] += 1

    return [
        MarketGap(
            skill=skill,
            jobs_missing=len(entry["job_ids"]),
            jobs_unlocked=entry["unlocked"],
            total_score_gain=round(entry["gain"], 3),
            job_ids=entry["job_ids"],
            resources=_resources_for(skill),
        )
        for skill, entry in per_skill.items()
    ]


def _skill_gaps(resume_keys: set[str], jobs: list[dict]) -> list[MarketGap]:
    per_skill: dict[str, list[str]] = {}
    seen_jobs: set[str] = set()

    for job in jobs:
        job_id = str(job["id"])
        if job_id in seen_jobs:
            continue
        seen_jobs.add(job_id)
        for skill in dict.fromkeys(job.get("skills") or []):
            if skill.lower() not in resume_keys:
                per_skill.setdefault(skill, []).append(job_id)

    return [
        MarketGap(
            skill=skill,
            jobs_missing=len(job_ids),
            jobs_unlocked=0,
            total_score_gain=0.0,
            job_ids=job_ids,
            resources=_resources_for(skill),
        )
        for skill, job_ids in per_skill.items()
    ]


def compute_market_gaps(
    resume: dict,
    jobs: list[dict],
    fit_reports: list[FitReport] | None = None,
    threshold: float = 0.7,
    top_n: int = 10,
) -> MarketGapReport:
    """
    Rank the skills whose acquisition would most help the saved jobs.

    Uses the "requirements" method when at least one fit report has
    method "requirements" with requirements; otherwise falls back to
    "skills_only". Results are sorted and truncated to top_n.
    """
    resume_keys = _resume_skill_keys(resume)
    usable = _usable_reports(fit_reports)

    if usable:
        gaps = _requirement_gaps(resume_keys, jobs, usable, threshold)
        gaps.sort(key=lambda g: (-g.jobs_unlocked, -g.total_score_gain, -g.jobs_missing, g.skill))
        method = "requirements"
    else:
        gaps = _skill_gaps(resume_keys, jobs)
        gaps.sort(key=lambda g: (-g.jobs_missing, g.skill))
        method = "skills_only"

    return MarketGapReport(threshold=threshold, gaps=gaps[:top_n], method=method)
