"""Public job-board APIs (Greenhouse, Lever, Ashby). No authentication needed."""
import html
from typing import Optional
from urllib.parse import parse_qs, urlparse

import httpx

from src.config.skills import ALL_SKILLS
from src.intake.errors import IntakeError
from src.intake.html_text import html_to_text
from src.parsing.skills_extraction import extract_skills
from src.parsing.text_utilities import normalize_text
from src.schemas import Job

MAX_BOARD_JOBS = 50

GREENHOUSE_HOSTS = {"boards.greenhouse.io", "job-boards.greenhouse.io", "job-boards.eu.greenhouse.io"}
LEVER_HOSTS = {"jobs.lever.co", "jobs.eu.lever.co"}
ASHBY_HOSTS = {"jobs.ashbyhq.com"}

_SOURCE = {"gh": "greenhouse", "lv": "lever", "ab": "ashby"}


def detect_ats(url: str) -> Optional[tuple[str, str, Optional[str]]]:
    """Return (provider, org, job_id_or_None) for a recognized ATS URL, else None."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    parts = [p for p in parsed.path.split("/") if p]
    if host in GREENHOUSE_HOSTS:
        if parts and parts[0] == "embed":
            q = parse_qs(parsed.query)
            if q.get("for"):
                return "greenhouse", q["for"][0], (q.get("token") or [None])[0]
            return None
        if not parts:
            return None
        job_id = parts[2] if len(parts) >= 3 and parts[1] == "jobs" else None
        return "greenhouse", parts[0], job_id
    if host in LEVER_HOSTS:
        if not parts:
            return None
        return "lever", parts[0], parts[1] if len(parts) >= 2 else None
    if host in ASHBY_HOSTS:
        if not parts:
            return None
        return "ashby", parts[0], parts[1] if len(parts) >= 2 else None
    return None


def _get_json(client: httpx.Client, url: str, what: str, optional: bool = False):
    try:
        resp = client.get(url, headers={"Accept": "application/json"}, follow_redirects=True)
    except httpx.HTTPError as e:
        if optional:
            return None
        raise IntakeError(f"Could not reach {what} ({e.__class__.__name__}). Check the URL or paste the posting text instead.")
    if resp.status_code == 404:
        if optional:
            return None
        raise IntakeError(f"{what} was not found (404). Check the link, or paste the posting text instead.")
    if resp.status_code >= 400:
        if optional:
            return None
        raise IntakeError(f"{what} returned an error (HTTP {resp.status_code}). Try again later or paste the posting text.")
    try:
        return resp.json()
    except ValueError:
        if optional:
            return None
        raise IntakeError(f"{what} did not return valid data. Paste the posting text instead.")


def _job(prefix: str, raw_id, title, company, body, url, location) -> Job:
    title = (title or "").strip() or "Untitled role"
    text = normalize_text(f"{title}\n{company}\n\n{body}")
    return Job(
        id=f"{prefix}-{raw_id}",
        title=title,
        company=company,
        text=text,
        skills=extract_skills(text, ALL_SKILLS),
        url=url or None,
        location=location or None,
        source=_SOURCE[prefix],
    )


def _newest_first(items: list[dict], key: str) -> list[dict]:
    if any(i.get(key) for i in items):
        return sorted(items, key=lambda i: str(i.get(key) or ""), reverse=True)
    return items


# ---------------------------------------------------------------- Greenhouse

def _gh_job(raw: dict, company: str) -> Job:
    body = html_to_text(html.unescape(raw.get("content") or ""))
    return _job("gh", raw.get("id"), raw.get("title"), company, body, raw.get("absolute_url"),
                (raw.get("location") or {}).get("name"))


def fetch_greenhouse(token: str, job_id: Optional[str], client: httpx.Client) -> list[Job]:
    base = f"https://boards-api.greenhouse.io/v1/boards/{token}"
    meta = _get_json(client, base, f"Greenhouse board '{token}'", optional=True)
    company = (meta or {}).get("name") or token.replace("-", " ").replace("_", " ").title()
    if job_id:
        raw = _get_json(client, f"{base}/jobs/{job_id}", f"Greenhouse job {job_id}")
        return [_gh_job(raw, company)]
    data = _get_json(client, f"{base}/jobs?content=true", f"Greenhouse board '{token}'")
    raws = _newest_first((data or {}).get("jobs") or [], "updated_at")[:MAX_BOARD_JOBS]
    return [_gh_job(r, company) for r in raws]


# --------------------------------------------------------------------- Lever

def _lv_job(raw: dict, company: str) -> Job:
    parts = [raw.get("descriptionPlain") or html_to_text(raw.get("description") or "")]
    for item in raw.get("lists") or []:
        heading = (item.get("text") or "").strip()
        if heading:
            parts.append(heading)
        parts.append(html_to_text(item.get("content") or ""))
    parts.append(raw.get("additionalPlain") or html_to_text(raw.get("additional") or ""))
    body = "\n\n".join(p for p in parts if p and p.strip())
    return _job("lv", raw.get("id"), raw.get("text"), company, body, raw.get("hostedUrl"),
                (raw.get("categories") or {}).get("location"))


def fetch_lever(slug: str, job_id: Optional[str], client: httpx.Client) -> list[Job]:
    company = slug.replace("-", " ").replace("_", " ").title()
    base = f"https://api.lever.co/v0/postings/{slug}"
    if job_id:
        raw = _get_json(client, f"{base}/{job_id}", f"Lever posting {job_id}")
        return [_lv_job(raw, company)]
    data = _get_json(client, f"{base}?mode=json", f"Lever board '{slug}'")
    if not isinstance(data, list):
        raise IntakeError(f"Lever board '{slug}' returned unexpected data. Paste the posting text instead.")
    raws = _newest_first(data, "createdAt")[:MAX_BOARD_JOBS]
    return [_lv_job(r, company) for r in raws]


# --------------------------------------------------------------------- Ashby

def _ab_job(raw: dict, company: str) -> Job:
    body = raw.get("descriptionPlain") or html_to_text(raw.get("descriptionHtml") or "")
    return _job("ab", raw.get("id"), raw.get("title"), company, body, raw.get("jobUrl"), raw.get("location"))


def fetch_ashby(org: str, job_id: Optional[str], client: httpx.Client) -> list[Job]:
    company = org.replace("-", " ").replace("_", " ").title()
    url = f"https://api.ashbyhq.com/posting-api/job-board/{org}?includeCompensation=false"
    data = _get_json(client, url, f"Ashby board '{org}'")
    raws = (data or {}).get("jobs") or []
    if job_id:
        raws = [r for r in raws if str(r.get("id")) == job_id]
        if not raws:
            raise IntakeError("That Ashby posting was not found; it may have been closed. Paste the posting text instead.")
    else:
        raws = _newest_first(raws, "publishedAt")[:MAX_BOARD_JOBS]
    return [_ab_job(r, company) for r in raws]


def fetch_ats(url: str, client: httpx.Client) -> Optional[list[Job]]:
    """Fetch jobs if `url` is a recognized ATS URL; return None if it isn't one."""
    found = detect_ats(url)
    if found is None:
        return None
    provider, org, job_id = found
    fetch = {"greenhouse": fetch_greenhouse, "lever": fetch_lever, "ashby": fetch_ashby}[provider]
    jobs = fetch(org, job_id, client)
    if not jobs:
        raise IntakeError(f"No open postings found on that {provider.title()} board.")
    return jobs
