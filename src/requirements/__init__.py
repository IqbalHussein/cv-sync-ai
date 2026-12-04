"""
Requirement-grounded fit scoring: extract requirements from a job, judge each
against numbered resume lines, and score with the fixed rubric.
"""
from concurrent.futures import ThreadPoolExecutor

from src.llm import LLMError
from src.matching.matcher import match_resume_to_jobs
from src.requirements.extract import extract_requirements
from src.requirements.judge import judge_requirements
from src.requirements.score import score_requirements
from src.schemas import FitReport

__all__ = ["build_fit_report", "build_fit_reports", "extract_requirements", "judge_requirements"]


def _fallback_report(resume: dict, job: dict, matcher) -> FitReport:
    """Hybrid skills+semantic score when requirement scoring isn't possible."""
    result = match_resume_to_jobs(
        [job], resume.get("skills_all", []), resume_data=resume, semantic=matcher is not False
    )[0]
    score = min(1.0, max(0.0, float(result["final_score"])))
    return FitReport(
        job_id=str(job["id"]),
        requirements=[],
        judgments=[],
        fit_score=score,
        must_have_gaps=0,
        method="fallback_hybrid",
    )


def build_fit_report(resume: dict, job: dict, llm=None, matcher=None) -> FitReport:
    """
    Build a requirement-grounded FitReport for one resume/job pair.

    Falls back to the hybrid matcher (method='fallback_hybrid') when the
    resume has no numbered lines, the LLM fails, or no requirements are found. matcher=False disables
    embeddings (retrieval and fallback semantics).
    """
    if not resume.get("lines"):
        return _fallback_report(resume, job, matcher)
    try:
        requirements = extract_requirements(job, llm=llm)
        judgments = judge_requirements(resume, job, requirements, llm=llm, matcher=matcher)
    except LLMError:
        return _fallback_report(resume, job, matcher)
    if not requirements:
        # Nothing checkable was found (e.g. a posting that is all boilerplate).
        return _fallback_report(resume, job, matcher)
    score, must_gaps = score_requirements(requirements, judgments)
    return FitReport(
        job_id=str(job["id"]),
        requirements=requirements,
        judgments=judgments,
        fit_score=score,
        must_have_gaps=must_gaps,
        method="requirements",
    )


def build_fit_reports(
    resume: dict, jobs: list[dict], llm=None, max_workers: int = 4, matcher=None
) -> list[FitReport]:
    """Build fit reports for several jobs concurrently, preserving job order."""
    if not jobs:
        return []
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        return list(pool.map(lambda job: build_fit_report(resume, job, llm=llm, matcher=matcher), jobs))
