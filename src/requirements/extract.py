"""
Requirement extraction: one LLM call turns a job posting into atomic,
standalone requirements (must vs nice, categorised, with canonical skills).
"""
from pydantic import BaseModel

from src.config.skills import ALL_SKILLS
from src.llm import get_llm
from src.schemas import Requirement

MAX_JOB_CHARS = 12000
MAX_REQUIREMENTS = 15

_CANONICAL = {s.lower(): s for s in ALL_SKILLS}


class RequirementList(BaseModel):
    """LLM reply wrapper for extraction."""
    requirements: list[Requirement]


def _build_prompt(job: dict) -> str:
    text = (job.get("text") or "")[:MAX_JOB_CHARS]
    return f"""You extract hiring requirements from a job posting.

Split the posting into atomic, standalone requirements (at most {MAX_REQUIREMENTS}). Each one must make sense on its own, without the rest of the posting.

Rules:
- kind: "must" for items under requirements / qualifications / "you have" / "what you'll need"; "nice" for "nice to have", "bonus", "preferred", "a plus".
- category: one of skill, years (years of experience), degree, cert, location, other.
- skills: only names from the allowed list below, spelled exactly as listed. Use [] if none apply.
- Ignore benefits, perks, salary, equal-opportunity text and company boilerplate.
- Merge near-duplicates. Do not invent requirements that are not in the posting.
- Number ids R1, R2, ... in order.

Allowed skills: {", ".join(ALL_SKILLS)}

Job title: {job.get("title", "")}
Company: {job.get("company", "")}

Job posting:
{text}
"""


def extract_requirements(job: dict, llm=None) -> list[Requirement]:
    """
    Extract atomic requirements from a job posting with one LLM call.

    Skills not in ALL_SKILLS are dropped (case-insensitive matches are mapped
    to the canonical name), the list is capped, and ids are renumbered R1..Rn.

    Raises:
        LLMError: if the LLM cannot produce a valid reply.
    """
    llm = llm or get_llm()
    result = llm.generate_json(_build_prompt(job), RequirementList)

    out: list[Requirement] = []
    for req in result.requirements[:MAX_REQUIREMENTS]:
        if not req.text.strip():
            continue
        skills: list[str] = []
        for s in req.skills:
            canon = _CANONICAL.get(s.strip().lower())
            if canon and canon not in skills:
                skills.append(canon)
        out.append(req.model_copy(update={"id": f"R{len(out) + 1}", "skills": skills}))
    return out
