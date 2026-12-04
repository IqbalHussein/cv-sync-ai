import io

import pytest
from docx import Document

from src.generation.cover_letter import LetterOutput, generate_grounded_cover_letter
from src.generation.grounding import check_grounding
from src.generation.resume_export import (
    build_tailored_lines,
    cover_letter_to_docx,
    resume_to_docx,
    resume_to_pdf,
)
from src.generation.tailor import LLMTailorOutput, tailor_resume
from src.llm import FakeLLM, LLMError
from src.parsing.resume_parser import parse_resume_from_file, parse_resume_text
from src.schemas import FitReport, Requirement, RequirementJudgment, TailoredBullet

RESUME_TEXT = """Jane Doe
jane@example.com, 555-123-4567

EXPERIENCE
Backend Developer
Acme Corp, Toronto, ON
- Built REST APIs in Python and Flask serving 2,000 daily users at Acme Corp
- Reduced report generation time from 3 hours to 20 minutes by caching queries in Redis
- Collaborated with designers and product managers to ship features on schedule

SKILLS
Python, Flask, Redis, SQL
"""


@pytest.fixture(scope="module")
def resume():
    return parse_resume_text(RESUME_TEXT)


def ids_of(resume, needle):
    return [l["id"] for l in resume["lines"] if needle in l["text"]][0]


def kinds(flags):
    return {(f.kind, f.text) for f in flags}


# --- grounding -------------------------------------------------------------

def test_grounding_flags_invented_metric():
    cited = ["Built REST APIs serving 2,000 daily users"]
    flags = check_grounding("Built APIs and led 12 stakeholders", cited, " ".join(cited))
    assert ("unsupported_number", "12") in kinds(flags)


def test_grounding_ignores_numbers_in_cited_text():
    cited = ["Built REST APIs serving 2,000 daily users and cut cost by 15%"]
    flags = check_grounding("Served 2000 users, cutting cost 15%", cited, cited[0])
    assert not [f for f in flags if f.kind == "unsupported_number"]


def test_grounding_derived_percentage_is_flagged():
    cited = ["Reduced time from 3 hours to 20 minutes"]
    flags = check_grounding("Cut time by 90%", cited, cited[0])
    assert ("unsupported_number", "90%") in kinds(flags)


def test_grounding_flags_unsupported_skill():
    resume_text = "Built APIs with Python and Flask"
    flags = check_grounding("Deployed services on Kubernetes", [resume_text], resume_text)
    assert any(f.kind == "unsupported_skill" and f.text == "Kubernetes" for f in flags)
    assert "resume" in [f for f in flags if f.kind == "unsupported_skill"][0].message


def test_grounding_flags_acronym_entity():
    resume_text = "Built APIs with Python"
    flags = check_grounding("Prepared systems for SOC 2 audits", [resume_text], resume_text)
    assert any(f.kind == "unsupported_entity" and "SOC" in f.text for f in flags)
    # not double-reported as a number
    assert not [f for f in flags if f.kind == "unsupported_number"]


def test_grounding_supported_entity_and_dedupe():
    resume_text = "Worked at Acme Corp on Python APIs. Used AWS."
    flags = check_grounding("Built Python APIs at Acme Corp using AWS", [resume_text], resume_text)
    assert not [f for f in flags if f.kind == "unsupported_entity"]
    flags = check_grounding("Led 12 and 12 people", ["x"], "x")
    assert len([f for f in flags if f.kind == "unsupported_number"]) == 1


def test_grounding_cited_ids_in_message():
    flags = check_grounding("Led 12 people", ["Led people"], "Led people", ["L3"])
    assert "L3" in flags[0].message


# --- tailoring ---------------------------------------------------------------

def _job():
    return {"id": "j1", "title": "Backend Engineer", "company": "Globex", "text": "Python APIs, Redis caching."}


def test_tailor_drops_invalid_citations_and_flags(resume):
    l_api = ids_of(resume, "REST APIs")
    l_cache = ids_of(resume, "Redis")
    out = LLMTailorOutput.model_validate({"bullets": [
        {"source_line_ids": [l_api], "rewritten": "Engineered Python REST APIs for 2,000 daily users", "requirement_ids": ["R1"]},
        {"source_line_ids": [], "rewritten": "No citation"},
        {"source_line_ids": ["L999"], "rewritten": "Bad citation"},
        {"source_line_ids": [l_cache], "rewritten": "Cut report time by 90% using Kubernetes caching"},
    ]})
    llm = FakeLLM(lambda p, s: out)
    res = tailor_resume(resume, _job(), llm=llm)
    assert res.dropped == 2
    assert [b.id for b in res.bullets] == ["T1", "T2"]
    assert res.bullets[0].flags == []
    assert res.bullets[0].original == resume["lines"][int(l_api[1:]) - 1]["text"]
    k = kinds(res.bullets[1].flags)
    assert ("unsupported_number", "90%") in k and ("unsupported_skill", "Kubernetes") in k
    assert "L" in llm.calls[0][0] and "Globex" in llm.calls[0][0]


def test_tailor_requirement_filter_and_cap(resume):
    l_api = ids_of(resume, "REST APIs")
    fit = FitReport(
        job_id="j1",
        requirements=[Requirement(id="R1", text="Build Python APIs", kind="must", category="skill")],
        judgments=[RequirementJudgment(requirement_id="R1", status="met", resume_line_ids=[l_api], reason="x")],
        fit_score=0.8, must_have_gaps=0,
    )
    bullets = [{"source_line_ids": [l_api], "rewritten": f"Built Python APIs {i}", "requirement_ids": ["R1", "R9"]} for i in range(3)]
    llm = FakeLLM(lambda p, s: {"bullets": bullets})
    res = tailor_resume(resume, _job(), fit_report=fit, llm=llm, max_bullets=2)
    assert len(res.bullets) == 2
    assert all(b.requirement_ids == ["R1"] for b in res.bullets)
    assert "[R1]" in llm.calls[0][0]


def test_tailor_llm_failure_raises(resume):
    def boom(p, s):
        raise LLMError("down")
    with pytest.raises(LLMError):
        tailor_resume(resume, _job(), llm=FakeLLM(boom))


def test_tailor_on_real_resume():
    r = parse_resume_from_file("data/resume.txt")
    target = next(l for l in r["lines"] if l["section"] in ("experience", "projects", "skills") and len(l["text"].split()) >= 6)
    llm = FakeLLM(lambda p, s: {"bullets": [{"source_line_ids": [target["id"]], "rewritten": "Built things with Python"}]})
    res = tailor_resume(r, _job(), llm=llm)
    assert res.bullets[0].source_line_ids == [target["id"]]


# --- cover letter --------------------------------------------------------------

def test_grounded_cover_letter_flags(resume):
    text = ("Dear Hiring Manager,\n\nI built Python APIs at Acme Corp for 2,000 users, managed 40 engineers, "
            "and ran Kubernetes clusters at Initech. I would love to join Globex as a Backend Engineer.")
    llm = FakeLLM(lambda p, s: LetterOutput(text=text))
    cl = generate_grounded_cover_letter(resume, _job(), llm=llm)
    k = kinds(cl.flags)
    assert ("unsupported_number", "40") in k
    assert ("unsupported_skill", "Kubernetes") in k
    assert ("unsupported_entity", "Initech") in k
    assert not any(f.text in ("2,000", "Acme Corp", "Globex") for f in cl.flags)
    assert cl.job_id == "j1"


# --- exports -------------------------------------------------------------------

def _accepted(resume):
    l_api = ids_of(resume, "REST APIs")
    l_cache = ids_of(resume, "Redis")
    return l_api, l_cache, [TailoredBullet(
        id="T1", source_line_ids=[l_api, l_cache], original="x",
        rewritten="Engineered Python APIs and Redis caching that cut report time",
    )]


def test_build_tailored_lines_replaces_and_removes(resume):
    l_api, l_cache, acc = _accepted(resume)
    out = build_tailored_lines(resume, acc)
    ids = [l["id"] for l in out]
    assert l_api in ids and l_cache not in ids
    assert next(l for l in out if l["id"] == l_api)["text"].startswith("Engineered")
    assert len(out) == len(resume["lines"]) - 1


def test_build_tailored_lines_shared_anchor_keeps_order(resume):
    l_api = ids_of(resume, "REST APIs")
    a = [TailoredBullet(id=f"T{i}", source_line_ids=[l_api], original="", rewritten=f"Rewrite {i}") for i in (1, 2)]
    out = build_tailored_lines(resume, a)
    texts = [l["text"] for l in out]
    assert texts.index("Rewrite 1") + 1 == texts.index("Rewrite 2")


def test_resume_docx_export(resume):
    l_api, l_cache, acc = _accepted(resume)
    data = resume_to_docx(resume, acc)
    assert data[:2] == b"PK"
    text = "\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs)
    assert acc[0].rewritten in text
    assert "Built REST APIs in Python" not in text
    assert "Jane Doe" in text and "Experience" in text


def test_resume_pdf_export(resume):
    _, _, acc = _accepted(resume)
    data = resume_to_pdf(resume, acc)
    assert data[:4] == b"%PDF" and len(data) > 1000


def test_real_resume_exports():
    r = parse_resume_from_file("data/resume.txt")
    assert resume_to_pdf(r, [])[:4] == b"%PDF"
    assert resume_to_docx(r, [])[:2] == b"PK"


def test_cover_letter_docx():
    data = cover_letter_to_docx("Dear Hiring Manager,\n\nHello **there**.", "Engineer", "Globex")
    assert data[:2] == b"PK"
    assert "Hello there." in "\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs)
