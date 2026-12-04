import pytest
import torch

from src.llm import FakeLLM, LLMError
from src.requirements import build_fit_report, build_fit_reports
from src.requirements.extract import RequirementList, extract_requirements
from src.requirements.judge import JudgmentList, judge_requirements, select_candidate_lines
from src.schemas import Requirement, RequirementJudgment


class FakeMatcher:
    """Bag-of-words embeddings so retrieval is deterministic without a model."""

    DIM = 256

    def encode_many(self, texts, batch_size=32):
        out = []
        for text in texts:
            v = torch.zeros(self.DIM)
            for w in text.lower().split():
                v[sum(map(ord, w)) % self.DIM] += 1
            out.append(v)
        return out

    def compute_similarity_score(self, a, b):
        denom = float(a.norm() * b.norm())
        return float(a @ b) / denom if denom else 0.0


RESUME = {
    "text": "Python developer",
    "sections": {},
    "skills_all": ["Python"],
    "lines": [
        {"id": "L1", "text": "Built Django services in Python for payments", "section": "experience"},
        {"id": "L2", "text": "Deployed containers with Docker on AWS", "section": "experience"},
        {"id": "L3", "text": "Organised the office kitchen rota", "section": "experience"},
        {"id": "L4", "text": "Python, Django, SQL", "section": "skills"},
        {"id": "L5", "text": "BSc Computer Science", "section": "education"},
    ],
}
JOB = {"id": 7, "title": "Backend Engineer", "company": "Acme", "text": "Python\nDocker", "skills": ["Python"]}

REQS = [
    Requirement(id="R1", text="Python experience", kind="must", category="skill", skills=["Python"]),
    Requirement(id="R2", text="Docker experience", kind="must", category="skill", skills=["Docker"]),
    Requirement(id="R3", text="Kubernetes", kind="nice", category="skill", skills=[]),
]


def test_extract_renumbers_and_filters_skills():
    raw = RequirementList(requirements=[
        Requirement(id="X9", text="Python expertise", kind="must", category="skill", skills=["python", "NotARealSkill"]),
        Requirement(id="X3", text="  ", kind="must", category="other"),
        Requirement(id="X1", text="BSc degree", kind="nice", category="degree", skills=[]),
    ])
    llm = FakeLLM(lambda prompt, schema: raw)
    reqs = extract_requirements(JOB, llm=llm)

    assert [r.id for r in reqs] == ["R1", "R2"]
    assert reqs[0].skills == ["Python"]  # canonical casing, unknown dropped
    assert reqs[1].kind == "nice"
    assert len(llm.calls) == 1 and llm.calls[0][1] is RequirementList


def test_extract_truncates_job_text():
    llm = FakeLLM(lambda p, s: RequirementList(requirements=[]))
    extract_requirements({"id": 1, "text": "x" * 50000}, llm=llm)
    assert len(llm.calls[0][0]) < 20000


def test_retrieval_includes_skills_and_education_lines():
    reqs = [REQS[1]]
    picked = select_candidate_lines(RESUME["lines"], reqs, matcher=FakeMatcher(), top_k=1)
    ids = [l["id"] for l in picked]
    assert ids == ["L2", "L4", "L5"]  # top hit + skills + education, document order


def test_retrieval_disabled_returns_all_lines():
    assert select_candidate_lines(RESUME["lines"], REQS, matcher=False) == RESUME["lines"]


def test_retrieval_caps_candidates():
    lines = [{"id": f"L{i}", "text": f"line {i}", "section": "experience"} for i in range(1, 101)]
    assert len(select_candidate_lines(lines, REQS, matcher=FakeMatcher(), top_k=50)) <= 40


def test_judge_cleans_citations_and_fills_missing():
    reply = JudgmentList(judgments=[
        RequirementJudgment(requirement_id="R1", status="met", resume_line_ids=["L1", "L99"], reason="ok"),
        RequirementJudgment(requirement_id="R2", status="partial", resume_line_ids=["L98"], reason="bad cite"),
        RequirementJudgment(requirement_id="R42", status="met", resume_line_ids=["L1"], reason="unknown"),
    ])
    llm = FakeLLM(lambda p, s: reply)
    out = judge_requirements(RESUME, JOB, REQS, llm=llm, matcher=False)

    assert [j.requirement_id for j in out] == ["R1", "R2", "R3"]
    assert out[0].status == "met" and out[0].resume_line_ids == ["L1"]
    assert out[1].status == "gap" and out[1].resume_line_ids == []
    assert out[2].status == "gap" and out[2].reason == "Not assessed"
    prompt = llm.calls[0][0]
    assert "[L1]" in prompt and "[R1]" in prompt


def test_judge_keeps_uncited_met_and_empties_gap_citations():
    reply = JudgmentList(judgments=[
        RequirementJudgment(requirement_id="R1", status="met", resume_line_ids=[], reason="ok"),
        RequirementJudgment(requirement_id="R2", status="gap", resume_line_ids=["L1"], reason="none"),
    ])
    out = judge_requirements(RESUME, JOB, REQS, llm=FakeLLM(lambda p, s: reply), matcher=False)
    assert out[0].status == "met"
    assert out[1].status == "gap" and out[1].resume_line_ids == []


def _responder(prompt, schema):
    if schema is RequirementList:
        return RequirementList(requirements=REQS[:2])
    return JudgmentList(judgments=[
        RequirementJudgment(requirement_id="R1", status="met", resume_line_ids=["L1"], reason="Python used"),
        RequirementJudgment(requirement_id="R2", status="partial", resume_line_ids=["L2"], reason="Docker seen"),
    ])


def test_build_fit_report_end_to_end():
    report = build_fit_report(RESUME, JOB, llm=FakeLLM(_responder), matcher=FakeMatcher())
    assert report.method == "requirements"
    assert report.job_id == "7"
    assert report.must_have_gaps == 0
    assert report.fit_score == pytest.approx(0.75)  # (2*1 + 2*0.5) / 4
    assert len(report.judgments) == 2


def test_build_fit_report_falls_back_on_llm_error():
    def boom(prompt, schema):
        raise LLMError("down")

    report = build_fit_report(RESUME, JOB, llm=FakeLLM(boom), matcher=False)
    assert report.method == "fallback_hybrid"
    assert report.requirements == [] and report.judgments == []
    assert 0.0 <= report.fit_score <= 1.0
    assert report.must_have_gaps == 0


def test_build_fit_report_falls_back_without_lines():
    llm = FakeLLM(_responder)
    resume = {k: v for k, v in RESUME.items() if k != "lines"}
    report = build_fit_report(resume, JOB, llm=llm, matcher=False)
    assert report.method == "fallback_hybrid"
    assert llm.calls == []


def test_build_fit_reports_preserves_order():
    jobs = [{**JOB, "id": i} for i in (1, 2, 3)]
    reports = build_fit_reports(RESUME, jobs, llm=FakeLLM(_responder), matcher=FakeMatcher())
    assert [r.job_id for r in reports] == ["1", "2", "3"]


def test_build_fit_report_falls_back_when_no_requirements_found():
    from src.llm import FakeLLM
    from src.requirements import build_fit_report
    from src.requirements.extract import RequirementList

    llm = FakeLLM(lambda prompt, schema: RequirementList(requirements=[]))
    resume = {"text": "Python", "sections": {}, "skills_all": ["Python"],
              "lines": [{"id": "L1", "text": "Python developer", "section": "skills"}]}
    job = {"id": 7, "title": "Dev", "company": "X", "text": "We offer great perks.", "skills": ["Python"]}
    report = build_fit_report(resume, job, llm=llm, matcher=False)
    assert report.method == "fallback_hybrid"
    assert report.job_id == "7"
