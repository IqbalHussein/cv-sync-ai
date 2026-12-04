"""Import a job posting from an arbitrary URL (JSON-LD first, readable-text fallback)."""
import hashlib
import html
import json
from typing import Optional
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

from src.config.skills import ALL_SKILLS
from src.intake.errors import IntakeError
from src.intake.html_text import html_to_text, soup_to_text
from src.parsing.skills_extraction import extract_skills
from src.parsing.text_utilities import normalize_text
from src.schemas import Job

MAX_BYTES = 2 * 1024 * 1024
MIN_TEXT_CHARS = 200
USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/124.0 Safari/537.36")
BLOCKED_DOMAINS = ("linkedin.com", "indeed.com")
LOGIN_MARKERS = ("sign in to continue", "log in to continue", "please log in", "please sign in",
                 "enable javascript", "verify you are human", "access denied")

PASTE_HINT = "Open the posting in your browser, copy the text, and paste it instead."


def check_url(url: str) -> str:
    """Validate and normalize a URL; refuse sites whose terms disallow scraping."""
    url = (url or "").strip()
    if not url:
        raise IntakeError("Enter a job posting URL or paste the posting text.")
    if "://" not in url:
        url = "https://" + url
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https") or "." not in host or " " in url:
        raise IntakeError("That doesn't look like a valid URL. Check the link or paste the posting text instead.")
    for d in BLOCKED_DOMAINS:
        if host == d or host.endswith("." + d):
            name = d.split(".")[0].title()
            raise IntakeError(f"{name} doesn't allow automated access to its postings. "
                              f"Copy the posting text from {name} and paste it instead.")
    return url


def _fetch_html(url: str, client: httpx.Client) -> str:
    try:
        with client.stream("GET", url, follow_redirects=True, timeout=10.0,
                           headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"}) as resp:
            if resp.status_code == 404:
                raise IntakeError("That page was not found (404). Check the link or paste the posting text instead.")
            if resp.status_code in (401, 403):
                raise IntakeError(f"The site blocked access (HTTP {resp.status_code}). {PASTE_HINT}")
            if resp.status_code >= 400:
                raise IntakeError(f"The site returned an error (HTTP {resp.status_code}). {PASTE_HINT}")
            ctype = resp.headers.get("content-type", "")
            if ctype and "html" not in ctype and "xml" not in ctype:
                raise IntakeError(f"That link isn't a web page ({ctype.split(';')[0]}). {PASTE_HINT}")
            buf = bytearray()
            for chunk in resp.iter_bytes():
                buf.extend(chunk)
                if len(buf) > MAX_BYTES:
                    raise IntakeError("That page is too large to import. " + PASTE_HINT)
            return bytes(buf).decode(resp.encoding or "utf-8", errors="replace")
    except IntakeError:
        raise
    except httpx.HTTPError as e:
        raise IntakeError(f"Could not fetch that page ({e.__class__.__name__}). Check the link or paste the posting text instead.")


def _iter_nodes(data):
    if isinstance(data, list):
        for x in data:
            yield from _iter_nodes(x)
    elif isinstance(data, dict):
        yield data
        if "@graph" in data:
            yield from _iter_nodes(data["@graph"])


def _is_job_posting(node: dict) -> bool:
    t = node.get("@type")
    return t == "JobPosting" or (isinstance(t, list) and "JobPosting" in t)


def _find_job_posting(soup: BeautifulSoup) -> Optional[dict]:
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or script.get_text() or "")
        except ValueError:
            continue
        for node in _iter_nodes(data):
            if _is_job_posting(node):
                return node
    return None


def _location(posting: dict) -> Optional[str]:
    locs = posting.get("jobLocation")
    if isinstance(locs, dict):
        locs = [locs]
    out = []
    for loc in locs or []:
        addr = loc.get("address") if isinstance(loc, dict) else None
        if isinstance(addr, str):
            out.append(addr)
        elif isinstance(addr, dict):
            bits = [addr.get("addressLocality"), addr.get("addressRegion"), addr.get("addressCountry")]
            bits = [b.get("name") if isinstance(b, dict) else b for b in bits]
            joined = ", ".join(b for b in bits if b)
            if joined:
                out.append(joined)
    if not out and posting.get("jobLocationType") == "TELECOMMUTE":
        return "Remote"
    return "; ".join(out) or None


def _domain_name(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    parts = host.split(".")
    return (parts[-2] if len(parts) >= 2 else host).replace("-", " ").title()


def _from_json_ld(posting: dict, url: str) -> Optional[tuple[str, str, str, Optional[str]]]:
    title = str(posting.get("title") or "").strip()
    org = posting.get("hiringOrganization")
    company = (org.get("name") if isinstance(org, dict) else org) or ""
    raw_desc = str(posting.get("description") or "")
    if "&lt;" in raw_desc:  # some sites double-escape the HTML
        raw_desc = html.unescape(raw_desc)
    desc = html_to_text(raw_desc)
    if not title or len(desc) < 50:
        return None
    return title, str(company).strip() or _domain_name(url), desc, _location(posting)


def _from_html(soup: BeautifulSoup, url: str) -> tuple[str, str, str]:
    og = soup.find("meta", property="og:site_name")
    company = (og.get("content") or "").strip() if og else ""
    h1 = soup.find("h1")
    title = h1.get_text(" ", strip=True) if h1 else ""
    if not title and soup.title:
        title = soup.title.get_text(" ", strip=True)
    for tag in soup.find_all(["script", "style", "nav", "header", "footer", "noscript", "form", "aside"]):
        tag.decompose()
    root = soup.find("main") or soup.find("article") or soup.body or soup
    return title, company or _domain_name(url), soup_to_text(root)


def import_url(url: str, client: httpx.Client) -> list[Job]:
    url = check_url(url)
    soup = BeautifulSoup(_fetch_html(url, client), "html.parser")
    location = None
    parsed = None
    posting = _find_job_posting(soup)
    if posting:
        parsed = _from_json_ld(posting, url)
    if parsed:
        title, company, body, location = parsed
    else:
        title, company, body = _from_html(soup, url)
    body = normalize_text(body)
    lowered = body.lower()
    if len(body) < MIN_TEXT_CHARS or (len(body) < 1500 and any(m in lowered for m in LOGIN_MARKERS)):
        raise IntakeError("Couldn't read a job posting from that page (it may need a login or load "
                          "its content with JavaScript). " + PASTE_HINT)
    title = title or body.splitlines()[0][:120]
    text = f"{title}\n{company}\n\n{body}"
    return [Job(
        id="url-" + hashlib.sha1(url.encode()).hexdigest()[:8],
        title=title, company=company, text=text,
        skills=extract_skills(text, ALL_SKILLS),
        url=url, location=location, source="url",
    )]
