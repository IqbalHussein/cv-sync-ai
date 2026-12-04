import json
from pathlib import Path

import httpx
import pytest

from src.intake import IntakeError, import_jobs
from src.intake.ats import detect_ats
from src.intake.html_text import html_to_text

FIX = Path(__file__).parent / "fixtures" / "intake"


def fx(name: str) -> str:
    return (FIX / name).read_text()


def make_client(routes: dict[str, tuple[int, str, str]]) -> httpx.Client:
    """routes: substring of URL -> (status, content_type, body). First match wins."""
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        for key, (status, ctype, body) in routes.items():
            if key in url:
                return httpx.Response(status, text=body, headers={"content-type": ctype})
        return httpx.Response(404, text="nope")
    return httpx.Client(transport=httpx.MockTransport(handler))


JSON = "application/json"
HTML = "text/html; charset=utf-8"


# ---------------------------------------------------------------- detection

@pytest.mark.parametrize("url,expected", [
    ("https://boards.greenhouse.io/acme", ("greenhouse", "acme", None)),
    ("https://boards.greenhouse.io/acme/jobs/4001", ("greenhouse", "acme", "4001")),
    ("https://job-boards.greenhouse.io/acme/jobs/4001?gh_src=x", ("greenhouse", "acme", "4001")),
    ("https://jobs.lever.co/globex", ("lever", "globex", None)),
    ("https://jobs.lever.co/globex/aaaa-1111", ("lever", "globex", "aaaa-1111")),
    ("https://jobs.ashbyhq.com/initech", ("ashby", "initech", None)),
    ("https://jobs.ashbyhq.com/initech/abc-123", ("ashby", "initech", "abc-123")),
    ("https://example.com/careers/1", None),
])
def test_detect_ats(url, expected):
    assert detect_ats(url) == expected


def test_html_to_text_bullets():
    text = html_to_text("<h3>Req</h3><p>Intro</p><ul><li>One</li><li>Two</li></ul>")
    assert [l for l in text.splitlines() if l] == ["Req", "Intro", "- One", "- Two"]


# ---------------------------------------------------------------- Greenhouse

GH_ROUTES = {
    "/jobs/4001": (200, JSON, fx("gh_job.json")),
    "/jobs?content=true": (200, JSON, fx("gh_board_jobs.json")),
    "/v1/boards/acme": (200, JSON, fx("gh_board_meta.json")),
}


def test_greenhouse_board():
    jobs, skipped = import_jobs(url="https://boards.greenhouse.io/acme", client=make_client(GH_ROUTES))
    assert skipped == 0
    assert [j.id for j in jobs] == ["gh-4002", "gh-4001"]  # newest first
    j = jobs[1]
    assert j.company == "Acme Robotics" and j.source == "greenhouse"
    assert j.location == "Toronto, ON" and j.url.endswith("/4001")
    assert "- 3+ years with Python" in j.text and "<" not in j.text
    assert "Python" in j.skills


def test_greenhouse_single_and_company_fallback():
    routes = {"/jobs/4001": GH_ROUTES["/jobs/4001"]}  # board meta -> 404
    jobs, _ = import_jobs(url="https://boards.greenhouse.io/acme-co/jobs/4001", client=make_client(routes))
    assert len(jobs) == 1 and jobs[0].id == "gh-4001"
    assert jobs[0].company == "Acme Co"


def test_board_cap_at_50():
    many = {"jobs": [{"id": i, "title": f"Engineer {i}", "content": "", "updated_at": f"2026-01-{i % 28 + 1:02d}"}
                     for i in range(80)]}
    routes = {"/jobs?content=true": (200, JSON, json.dumps(many))}
    jobs, _ = import_jobs(url="https://boards.greenhouse.io/big", client=make_client(routes))
    assert len(jobs) == 50


# --------------------------------------------------------------------- Lever

def test_lever_board_and_single():
    routes = {
        "/postings/globex/aaaa-1111": (200, JSON, fx("lever_job.json")),
        "/postings/globex?mode=json": (200, JSON, fx("lever_board.json")),
    }
    client = make_client(routes)
    jobs, _ = import_jobs(url="https://jobs.lever.co/globex", client=client)
    assert [j.id for j in jobs] == ["lv-bbbb-2222", "lv-aaaa-1111"]
    assert jobs[0].location == "Remote" and jobs[0].source == "lever"

    jobs, _ = import_jobs(url="https://jobs.lever.co/globex/aaaa-1111", client=client)
    j = jobs[0]
    assert j.title == "Machine Learning Engineer" and j.company == "Globex"
    assert "What you'll do" in j.text and "- Build training pipelines" in j.text
    assert "equal opportunity" in j.text
    assert j.url == "https://jobs.lever.co/globex/aaaa-1111"


# --------------------------------------------------------------------- Ashby

def test_ashby_board_and_single():
    routes = {"/job-board/initech": (200, JSON, fx("ashby_board.json"))}
    client = make_client(routes)
    jobs, _ = import_jobs(url="https://jobs.ashbyhq.com/initech", client=client)
    assert [j.title for j in jobs] == ["Designer", "Platform Engineer"]
    assert "- Figma" in jobs[0].text  # HTML fallback

    jobs, _ = import_jobs(
        url="https://jobs.ashbyhq.com/initech/11111111-2222-3333-4444-555555555555", client=client)
    assert len(jobs) == 1 and jobs[0].id == "ab-11111111-2222-3333-4444-555555555555"
    assert jobs[0].location == "Remote - Canada" and jobs[0].source == "ashby"

    with pytest.raises(IntakeError):
        import_jobs(url="https://jobs.ashbyhq.com/initech/missing", client=client)


# ------------------------------------------------------------------- generic

def test_json_ld():
    client = make_client({"example.com": (200, HTML, fx("page_jsonld.html"))})
    jobs, _ = import_jobs(url="https://example.com/jobs/ds", client=client)
    j = jobs[0]
    assert (j.title, j.company, j.source) == ("Data Scientist", "Wayne Analytics", "url")
    assert j.location == "Ottawa, ON, CA"
    assert j.id.startswith("url-") and len(j.id) == 12
    assert "- Own experiments end to end" in j.text
    assert "Python" in j.skills


def test_json_ld_graph():
    client = make_client({"example.com": (200, HTML, fx("page_graph.html"))})
    jobs, _ = import_jobs(url="https://example.com/jobs/devops", client=client)
    assert jobs[0].title == "DevOps Engineer"
    assert jobs[0].company == "Stark Industries"
    assert jobs[0].location == "Remote"


def test_html_fallback():
    client = make_client({"example.com": (200, HTML, fx("page_plain.html"))})
    jobs, _ = import_jobs(url="https://www.example.com/x", client=client)
    j = jobs[0]
    assert j.title == "Software Developer" and j.company == "Umbrella Corp"
    assert "- Python and Django experience" in j.text
    assert "Site header" not in j.text and "Copyright" not in j.text and "var x" not in j.text


def test_login_wall_and_thin_page():
    client = make_client({"example.com": (200, HTML, fx("page_login.html"))})
    with pytest.raises(IntakeError, match="paste"):
        import_jobs(url="https://example.com/job", client=client)


@pytest.mark.parametrize("url", [
    "https://www.linkedin.com/jobs/view/123",
    "https://ca.indeed.com/viewjob?jk=abc",
])
def test_linkedin_indeed_refused_without_network(url):
    def boom(request):
        raise AssertionError("must not fetch")
    client = httpx.Client(transport=httpx.MockTransport(boom))
    with pytest.raises(IntakeError, match="paste"):
        import_jobs(url=url, client=client)


def test_404_and_bad_url():
    client = make_client({})
    with pytest.raises(IntakeError, match="404"):
        import_jobs(url="https://example.com/gone", client=client)
    with pytest.raises(IntakeError, match="404"):
        import_jobs(url="https://boards.greenhouse.io/nobody", client=client)
    with pytest.raises(IntakeError):
        import_jobs(url="not a url", client=client)
    with pytest.raises(IntakeError):
        import_jobs()


# ---------------------------------------------------------------------- text

def test_text_multiple_with_separator():
    text = (
        "Senior Software Engineer\nAcme Corp\nToronto, ON\nWe use Python and Docker.\n"
        "====\n"
        "Data Engineer\nGlobex\nRemote\nSQL and Airflow experience.\n"
        "====\n"
        "random unparseable blurb\n"
    )
    jobs, skipped = import_jobs(text=text)
    assert [j.company for j in jobs] == ["Acme Corp", "Globex"]
    assert skipped == 1
    assert all(j.source == "text" and j.id.startswith("txt-") for j in jobs)
    assert len({j.id for j in jobs}) == 2
    assert "Python" in jobs[0].skills


def test_text_single_parsed():
    jobs, skipped = import_jobs(text="Software Engineer\nAcme Corp\nToronto, ON\nPython and Docker required.")
    assert skipped == 0 and len(jobs) == 1
    assert jobs[0].title == "Software Engineer" and jobs[0].company == "Acme Corp"


def test_text_single_unparseable_falls_back():
    body = "\n  \nWe need someone great\nto do things with Python."
    jobs, skipped = import_jobs(text=body)
    assert skipped == 0 and len(jobs) == 1
    assert jobs[0].title == "We need someone great"
    assert jobs[0].company == "Unknown company"
    assert "Python" in jobs[0].skills


def test_text_separator_but_nothing_parseable():
    with pytest.raises(IntakeError):
        import_jobs(text="blah\n====\nblah blah")
