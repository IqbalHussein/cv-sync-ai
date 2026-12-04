import os
from src.generation import get_gemini_client

DEFAULT_MODEL = "gemini-2.5-flash"

MAX_SECTION_CHARS = 2500


class CoverLetterError(RuntimeError):
    """Raised when a cover letter cannot be generated."""

PROMPT_TEMPLATE = (
    "You are an expert career coach writing a professional cover letter. "
    "Write a concise, 3-paragraph cover letter in Markdown format.\n\n"
    "Candidate summary:\n{summary}\n\n"
    "Candidate experience:\n{experience}\n\n"
    "Candidate projects:\n{projects}\n\n"
    "Candidate skills: {skills}\n\n"
    "Target role: {title} at {company}\n"
    "Skills the candidate matches for this role: {matched_skills}\n\n"
    "Structure:\n"
    "Paragraph 1: State interest in the {title} role at {company}. "
    "Begin with 'Dear Hiring Manager,'.\n"
    "Paragraph 2: Highlight how the candidate's experience aligns with the "
    "role, specifically referencing these matched skills: {matched_skills}. "
    "Be specific and draw from the candidate experience and projects above. "
    "Do not fabricate experience.\n"
    "Paragraph 3: Enthusiastic closing with a call to action.\n\n"
    "Keep the tone professional yet personable. Do not use placeholder "
    "brackets. Output only the letter text."
)



def generate_cover_letter(resume_data: dict, match_result: dict) -> str:
    """
    Generate a 3-paragraph cover letter bridging the candidate's resume
    with a specific job's requirements using the Gemini API.

    Args:
        resume_data: Parsed resume dictionary containing 'sections' and
            'skills_all'.
        match_result: A single match result dictionary containing 'title',
            'company', and 'matched_skills'.

    Returns:
        A Markdown-formatted cover letter string.

    Raises:
        CoverLetterError: If the API key is missing, the API call fails, or
            the model returns no text.
    """
    sections = resume_data.get("sections", {})
    summary = sections.get("summary", "")
    experience = sections.get("experience", "")[:MAX_SECTION_CHARS]
    projects = sections.get("projects", "")[:MAX_SECTION_CHARS]
    skills = resume_data.get("skills_all", [])
    title = match_result.get("title", "the open position")
    company = match_result.get("company", "your company")
    matched_skills = match_result.get("matched_skills", [])

    prompt = PROMPT_TEMPLATE.format(
        summary=summary or "Not provided",
        experience=experience or "Not provided",
        projects=projects or "Not provided",
        skills=", ".join(skills),
        title=title,
        company=company,
        matched_skills=", ".join(matched_skills) if matched_skills else "general professional skills",
    )

    try:
        client = get_gemini_client()
        response = client.models.generate_content(
            model=os.environ.get("GEMINI_MODEL", DEFAULT_MODEL),
            contents=prompt,
        )
    except Exception as e:
        raise CoverLetterError(f"Cover letter generation failed: {e}") from e

    if not response.text:
        raise CoverLetterError("Cover letter generation returned no text.")
    return response.text.strip()


# ---------------------------------------------------------------------------
# 2.0: grounded cover letter (structured LLM, with grounding flags)
# ---------------------------------------------------------------------------
from typing import Optional  # noqa: E402

from pydantic import BaseModel  # noqa: E402

from src.generation.grounding import check_grounding  # noqa: E402
from src.llm import LLMError, get_llm  # noqa: E402
from src.schemas import CoverLetter, FitReport  # noqa: E402


class LetterOutput(BaseModel):
    text: str


GROUNDED_PROMPT = (
    "You are an expert career coach writing a professional cover letter. "
    "Write a concise 3-paragraph letter (plain text, no Markdown). Begin with 'Dear Hiring Manager,'.\n\n"
    "Target role: {title} at {company}\n\n"
    "Job requirements the candidate meets (mention the strongest, with evidence from the resume):\n{met}\n\n"
    "Resume:\n{resume}\n\n"
    "Rules: use ONLY facts, numbers, tools, employers and outcomes that appear in the resume. "
    "Never invent experience. No placeholder brackets. Paragraph 3 is an enthusiastic closing with a call to action. "
    "Return JSON {{\"text\": \"...\"}}."
)


def generate_grounded_cover_letter(
    resume: dict,
    job: dict,
    fit_report: Optional[FitReport] = None,
    llm=None,
) -> CoverLetter:
    """Generate a cover letter and flag numbers/skills/entities not found in the resume."""
    llm = llm or get_llm()
    resume_text = resume.get("text", "")
    title = job.get("title", "the open position")
    company = job.get("company", "your company")

    met = "(none provided)"
    if fit_report is not None:
        met_ids = {j.requirement_id for j in fit_report.judgments if j.status in ("met", "partial")}
        rows = [f"- {r.text}" for r in fit_report.requirements if r.id in met_ids]
        met = "\n".join(rows) or met

    prompt = GROUNDED_PROMPT.format(
        title=title, company=company, met=met, resume=resume_text[: MAX_SECTION_CHARS * 3]
    )
    try:
        out = llm.generate_json(prompt, LetterOutput)
    except LLMError:
        raise
    except Exception as e:
        raise LLMError(f"Cover letter generation failed: {e}") from e

    text = out.text.strip()
    flags = check_grounding(text, [resume_text], resume_text, extra_allowed_text=f"{title} {company}")
    return CoverLetter(job_id=str(job.get("id", "")), text=text, flags=flags)
