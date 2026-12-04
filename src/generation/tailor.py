"""
Grounded resume tailoring: the LLM rewrites existing resume lines to surface
evidence relevant to a job. Every bullet must cite 1-2 source lines, and each
rewrite is checked by check_grounding() so invented facts get flagged.
"""
from typing import Optional

from pydantic import BaseModel, Field

from src.generation.grounding import check_grounding
from src.llm import LLMError, get_llm
from src.parsing.resume_lines import format_lines_for_prompt, lines_by_id
from src.schemas import FitReport, TailoredBullet, TailorResult

TAILOR_SECTIONS = {"experience", "projects", "leadership", "skills"}
MIN_WORDS = 6
JOB_TEXT_LIMIT = 6000


class LLMBullet(BaseModel):
    source_line_ids: list[str] = Field(description="1-2 resume line ids, e.g. ['L12']")
    rewritten: str
    requirement_ids: list[str] = []


class LLMTailorOutput(BaseModel):
    bullets: list[LLMBullet]


PROMPT = """You tailor a candidate's resume to a job by rewriting EXISTING resume lines.

Job: {title} at {company}

{requirements_block}

Resume lines (cite them by id):
{lines}

Rules:
- Rewrite only to surface evidence relevant to this job, using the job's own language where the resume supports it.
- Every bullet MUST cite 1-2 source lines in source_line_ids.
- NEVER add numbers, tools, technologies, employers, scopes, or outcomes that are absent from the cited lines.
- Keep each bullet to 30 words or fewer and start with a strong action verb.
- Do NOT rewrite lines that are irrelevant to the job.
- Return at most {max_bullets} bullets, most relevant first.
- requirement_ids: ids of the job requirements the bullet addresses (only ids listed above; may be empty).
"""


def candidate_lines(resume: dict) -> list[dict]:
    return [
        l for l in resume.get("lines", [])
        if l["section"] in TAILOR_SECTIONS and len(l["text"].split()) >= MIN_WORDS
    ]


def _requirements_block(job: dict, fit_report: Optional[FitReport]) -> str:
    if fit_report is None:
        return "Job description:\n" + (job.get("text") or "")[:JOB_TEXT_LIMIT]
    status = {j.requirement_id: j.status for j in fit_report.judgments}
    order = {"partial": 0, "met": 1, "gap": 2}
    reqs = sorted(fit_report.requirements, key=lambda r: order.get(status.get(r.id, "gap"), 2))
    rows = [f"[{r.id}] ({r.kind}, resume status: {status.get(r.id, 'gap')}) {r.text}" for r in reqs]
    return "Job requirements (partial/met first; focus on those):\n" + "\n".join(rows)


def tailor_resume(
    resume: dict,
    job: dict,
    fit_report: Optional[FitReport] = None,
    llm=None,
    max_bullets: int = 8,
) -> TailorResult:
    """Return grounded rewrites of resume lines for `job`. Raises LLMError on LLM failure."""
    llm = llm or get_llm()
    cands = candidate_lines(resume)
    job_id = str(job.get("id", ""))
    if not cands:
        return TailorResult(job_id=job_id, bullets=[], dropped=0)

    prompt = PROMPT.format(
        title=job.get("title", ""),
        company=job.get("company", ""),
        requirements_block=_requirements_block(job, fit_report),
        lines=format_lines_for_prompt(cands),
        max_bullets=max_bullets,
    )
    try:
        out = llm.generate_json(prompt, LLMTailorOutput)
    except LLMError:
        raise
    except Exception as e:
        raise LLMError(f"Tailoring failed: {e}") from e

    index = lines_by_id(resume.get("lines", []))
    valid_reqs = {r.id for r in fit_report.requirements} if fit_report else None
    resume_text = resume.get("text", "")

    bullets: list[TailoredBullet] = []
    dropped = 0
    for b in out.bullets:
        ids = list(dict.fromkeys(b.source_line_ids))
        rewritten = b.rewritten.strip()
        if not ids or not rewritten or any(i not in index for i in ids):
            dropped += 1
            continue
        if len(bullets) >= max_bullets:
            break
        cited = [index[i]["text"] for i in ids]
        reqs = [r for r in b.requirement_ids if valid_reqs is None or r in valid_reqs]
        bullets.append(TailoredBullet(
            id=f"T{len(bullets) + 1}",
            source_line_ids=ids,
            original=" ".join(cited),
            rewritten=rewritten,
            requirement_ids=reqs,
            flags=check_grounding(rewritten, cited, resume_text, ids),
        ))
    return TailorResult(job_id=job_id, bullets=bullets, dropped=dropped)
