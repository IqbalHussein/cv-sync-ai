"""Job intake: turn a URL or pasted text into Job records."""
import hashlib
from typing import Optional

import httpx

from src.config.skills import ALL_SKILLS
from src.intake import ats, generic
from src.intake.errors import IntakeError
from src.parsing.job_parser import parse_jobs_from_text
from src.parsing.skills_extraction import extract_skills
from src.schemas import Job

__all__ = ["import_jobs", "IntakeError"]

UNKNOWN_COMPANY = "Unknown company"


def _text_id(text: str, used: set[str]) -> str:
    base = "txt-" + hashlib.sha1(text.encode()).hexdigest()[:8]
    jid, n = base, 2
    while jid in used:
        jid, n = f"{base}-{n}", n + 1
    used.add(jid)
    return jid


def _import_text(text: str) -> tuple[list[Job], int]:
    parsed, skipped = parse_jobs_from_text(text)
    used: set[str] = set()
    if "====" in text:
        if not parsed:
            raise IntakeError("No job postings could be identified in that text. Each posting needs a title and "
                              "company; separate postings with a line of ====.")
        jobs = [Job(id=_text_id(p["text"], used), title=p["title"], company=p["company"], text=p["text"].strip(),
                    skills=extract_skills(p["text"], ALL_SKILLS), source="text") for p in parsed]
        return jobs, skipped
    if parsed:
        title, company = parsed[0]["title"], parsed[0]["company"]
    else:
        first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
        title, company = first[:120], UNKNOWN_COMPANY
    job = Job(id=_text_id(text, used), title=title, company=company, text=text.strip(),
              skills=extract_skills(text, ALL_SKILLS), source="text")
    return [job], 0


def import_jobs(url: Optional[str] = None, text: Optional[str] = None,
                client: Optional[httpx.Client] = None) -> tuple[list[Job], int]:
    """Import jobs from a URL (ATS board/posting or any page) or pasted text.

    Returns (jobs, skipped). Raises IntakeError with a user-facing message on failure.
    """
    if url and url.strip():
        own = client is None
        client = client or httpx.Client(timeout=10.0)
        try:
            checked = generic.check_url(url)
            jobs = ats.fetch_ats(checked, client)
            if jobs is None:
                jobs = generic.import_url(checked, client)
        finally:
            if own:
                client.close()
        return jobs, 0
    if text and text.strip():
        return _import_text(text)
    raise IntakeError("Provide a job posting URL or paste the posting text.")
