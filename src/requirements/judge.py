"""
Requirement judging: retrieve the most relevant resume lines per requirement,
then ask the LLM (one call) to judge each requirement with line citations.
"""
from pydantic import BaseModel

from src.llm import get_llm
from src.matching.semantic import get_semantic_matcher
from src.parsing.resume_lines import format_lines_for_prompt
from src.schemas import Requirement, RequirementJudgment

ALWAYS_SECTIONS = ("skills", "education")
MAX_CANDIDATE_LINES = 40


class JudgmentList(BaseModel):
    """LLM reply wrapper for judging."""
    judgments: list[RequirementJudgment]


def select_candidate_lines(
    lines: list[dict], requirements: list[Requirement], matcher=None, top_k: int = 6
) -> list[dict]:
    """
    Pick the resume lines worth showing the LLM, in document order.

    Union of each requirement's top_k lines by embedding similarity plus every
    'skills' and 'education' line, capped at MAX_CANDIDATE_LINES (retrieved
    lines win over always-included ones when the cap bites). matcher=False
    skips retrieval and returns all lines.
    """
    if matcher is False or not lines or not requirements:
        return list(lines)
    matcher = matcher or get_semantic_matcher()

    req_embs = matcher.encode_many([r.text for r in requirements])
    line_embs = matcher.encode_many([l["text"] for l in lines])

    best: dict[int, float] = {}
    for r_emb in req_embs:
        sims = [(matcher.compute_similarity_score(r_emb, l_emb), i) for i, l_emb in enumerate(line_embs)]
        sims.sort(key=lambda x: (-x[0], x[1]))
        for sim, i in sims[:top_k]:
            best[i] = max(best.get(i, sim), sim)

    chosen = set(sorted(best, key=lambda i: (-best[i], i))[:MAX_CANDIDATE_LINES])
    for i, l in enumerate(lines):
        if len(chosen) >= MAX_CANDIDATE_LINES:
            break
        if l["section"] in ALWAYS_SECTIONS:
            chosen.add(i)
    return [lines[i] for i in sorted(chosen)]


def _build_prompt(job: dict, requirements: list[Requirement], candidates: list[dict]) -> str:
    reqs = "\n".join(f"[{r.id}] ({r.kind}, {r.category}) {r.text}" for r in requirements)
    return f"""You judge how well a resume satisfies each requirement of a job posting.

Job: {job.get("title", "")} at {job.get("company", "")}

Requirements:
{reqs}

Resume lines (each is "[id] (section) text"):
{format_lines_for_prompt(candidates)}

Return one judgment per requirement id, with:
- status: "met" (clearly satisfied), "partial" (related or only partly satisfied), or "gap" (no support).
- resume_line_ids: ids of the resume lines that support the judgment. Cite ONLY ids from the list above. A gap must have an empty list.
- reason: at most 25 words.

Rules:
- Never assume a skill or experience that is not written in the lines.
- Be strict about years of experience and degrees: if the required years or degree level are not clearly shown, use "partial" at best, or "gap" if there is no evidence.
- A related but different technology is "partial", not "met".
"""


def _clean(
    requirements: list[Requirement], judgments: list[RequirementJudgment], valid_ids: set[str]
) -> list[RequirementJudgment]:
    """Drop invalid citations and unknown ids, fill missing judgments, in requirement order."""
    known = {r.id for r in requirements}
    by_req: dict[str, RequirementJudgment] = {}
    for j in judgments:
        if j.requirement_id not in known or j.requirement_id in by_req:
            continue
        cited = list(dict.fromkeys(j.resume_line_ids))
        valid = [i for i in cited if i in valid_ids]
        update: dict = {"resume_line_ids": valid}
        if j.status == "gap":
            update["resume_line_ids"] = []
        elif cited and not valid:
            update.update(status="gap", reason="No valid evidence cited")
        by_req[j.requirement_id] = j.model_copy(update=update)

    return [
        by_req.get(r.id)
        or RequirementJudgment(requirement_id=r.id, status="gap", resume_line_ids=[], reason="Not assessed")
        for r in requirements
    ]


def judge_requirements(
    resume: dict,
    job: dict,
    requirements: list[Requirement],
    llm=None,
    matcher=None,
    top_k: int = 6,
) -> list[RequirementJudgment]:
    """
    Judge every requirement against the resume with one LLM call.

    Returns exactly one judgment per requirement, in order. Citations to line
    ids that don't exist in the resume are removed; a met/partial judgment
    whose citations were all invalid becomes a gap; requirements the LLM
    skipped become gaps ("Not assessed").

    Raises:
        LLMError: if the LLM cannot produce a valid reply.
    """
    if not requirements:
        return []
    lines = resume.get("lines") or []
    candidates = select_candidate_lines(lines, requirements, matcher=matcher, top_k=top_k)
    llm = llm or get_llm()
    result = llm.generate_json(_build_prompt(job, requirements, candidates), JudgmentList)
    return _clean(requirements, result.judgments, {l["id"] for l in lines})
