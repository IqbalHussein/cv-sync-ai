from src.learning.market_gaps import compute_market_gaps
from src.learning.pathways import RESOURCE_CATALOG
from src.requirements.score import score_requirements
from src.schemas import FitReport, Requirement, RequirementJudgment


def make_report(job_id, reqs):
    """reqs: list of (requirement_id, kind, skills, status)."""
    requirements = [
        Requirement(id=rid, text=rid, kind=kind, category="skill", skills=skills)
        for rid, kind, skills, _ in reqs
    ]
    judgments = [
        RequirementJudgment(requirement_id=rid, status=status, reason="test")
        for rid, _, _, status in reqs
    ]
    fit, must_gaps = score_requirements(requirements, judgments)
    return FitReport(
        job_id=str(job_id),
        requirements=requirements,
        judgments=judgments,
        fit_score=fit,
        must_have_gaps=must_gaps,
        method="requirements",
    )


def by_skill(report):
    return {g.skill: g for g in report.gaps}


def test_skill_that_flips_must_have_gap_crosses_threshold():
    # Score before: earned 3/5 = 0.6, capped at 0.65 by one must-have gap.
    # Meeting AWS flips R2 -> earned 5/5 = 1.0, no gaps left.
    resume = {"skills_all": ["Python", "Docker"]}
    jobs = [{"id": 1, "skills": ["AWS", "Python", "Docker"]}]
    report = make_report(
        1,
        [
            ("R1", "must", ["Python"], "met"),
            ("R2", "must", ["AWS"], "gap"),
            ("R3", "nice", ["Docker"], "met"),
        ],
    )

    result = compute_market_gaps(resume, jobs, [report])

    assert result.method == "requirements"
    assert result.threshold == 0.7
    assert len(result.gaps) == 1
    gap = result.gaps[0]
    assert gap.skill == "AWS"
    assert gap.jobs_missing == 1
    assert gap.jobs_unlocked == 1
    assert gap.total_score_gain == 0.4
    assert gap.job_ids == ["1"]


def test_resources_attached_from_catalog():
    resume = {"skills_all": ["Python", "Docker"]}
    jobs = [{"id": 1, "skills": ["AWS"]}]
    report = make_report(
        1,
        [
            ("R1", "must", ["Python"], "met"),
            ("R2", "must", ["AWS"], "gap"),
            ("R3", "nice", ["Docker"], "met"),
        ],
    )

    gap = compute_market_gaps(resume, jobs, [report]).gaps[0]

    expected = RESOURCE_CATALOG["AWS"]
    assert len(gap.resources) == len(expected) == 2
    for res, entry in zip(gap.resources, expected):
        assert res.skill == "AWS"
        assert res.title == entry["title"]
        assert res.url == entry["url"]
        assert res.type == entry["type"]


def test_requirement_needing_two_missing_skills_is_not_flipped_by_one():
    # R2 needs AWS AND Kubernetes; meeting only AWS leaves R2 a gap.
    resume = {"skills_all": ["Python"]}
    jobs = [{"id": "2", "skills": ["AWS", "Kubernetes", "Python"]}]
    report = make_report(
        "2",
        [
            ("R1", "must", ["Python"], "met"),
            ("R2", "must", ["AWS", "Kubernetes"], "gap"),
        ],
    )

    result = compute_market_gaps(resume, jobs, [report])
    gaps = by_skill(result)

    for skill in ("AWS", "Kubernetes"):
        assert gaps[skill].jobs_missing == 1
        assert gaps[skill].jobs_unlocked == 0
        assert gaps[skill].total_score_gain == 0.0


def test_sorting_and_top_n():
    resume = {"skills_all": ["Python"]}
    jobs = [
        {"id": 1, "skills": ["AWS", "Python"]},
        {"id": 2, "skills": ["Terraform", "Python"]},
        {"id": 3, "skills": ["Go", "Python"]},
    ]
    # Job 1: 0.6 before, 1.0 after AWS -> AWS unlocks it.
    job1 = make_report(
        1,
        [
            ("R1", "must", ["Python"], "met"),
            ("R2", "must", ["AWS"], "gap"),
            ("R3", "nice", ["Linux"], "met"),
        ],
    )
    # Jobs 2 and 3: 0.75 before (already above threshold), gain 0.25 each.
    job2 = make_report(
        2,
        [
            ("R1", "must", ["Python"], "met"),
            ("R2", "nice", ["Terraform"], "gap"),
            ("R3", "nice", ["Linux"], "met"),
        ],
    )
    job3 = make_report(
        3,
        [
            ("R1", "must", ["Python"], "met"),
            ("R2", "nice", ["Go"], "gap"),
            ("R3", "nice", ["Linux"], "met"),
        ],
    )

    result = compute_market_gaps(resume, jobs, [job1, job2, job3])
    assert [g.skill for g in result.gaps] == ["AWS", "Go", "Terraform"]
    assert result.gaps[0].jobs_unlocked == 1
    assert result.gaps[1].jobs_unlocked == 0
    assert result.gaps[1].total_score_gain == 0.25

    top = compute_market_gaps(resume, jobs, [job1, job2, job3], top_n=2)
    assert [g.skill for g in top.gaps] == ["AWS", "Go"]


def test_reports_not_matching_saved_jobs_are_ignored():
    resume = {"skills_all": ["Python"]}
    jobs = [{"id": 1, "skills": ["AWS"]}]
    report = make_report(
        99,
        [
            ("R1", "must", ["Python"], "met"),
            ("R2", "must", ["AWS"], "gap"),
        ],
    )

    result = compute_market_gaps(resume, jobs, [report])

    assert result.method == "requirements"
    assert result.gaps == []


def test_skills_only_fallback_without_reports():
    resume = {"skills_all": ["Python"]}
    jobs = [
        {"id": 1, "skills": ["AWS", "Python", "Docker"]},
        {"id": 2, "skills": ["AWS", "Go"]},
        {"id": 3, "skills": ["Go"]},
    ]

    result = compute_market_gaps(resume, jobs, None)

    assert result.method == "skills_only"
    assert [(g.skill, g.jobs_missing) for g in result.gaps] == [
        ("AWS", 2),
        ("Go", 2),
        ("Docker", 1),
    ]
    for gap in result.gaps:
        assert gap.jobs_unlocked == 0
        assert gap.total_score_gain == 0.0
    assert result.gaps[0].job_ids == ["1", "2"]
    assert len(result.gaps[0].resources) == 2


def test_fallback_when_reports_are_unusable():
    resume = {"skills_all": ["Python"]}
    jobs = [{"id": 1, "skills": ["AWS"]}]
    empty_fallback = FitReport(
        job_id="1",
        requirements=[],
        judgments=[],
        fit_score=0.0,
        must_have_gaps=0,
        method="fallback_hybrid",
    )

    result = compute_market_gaps(resume, jobs, [empty_fallback])

    assert result.method == "skills_only"
    assert [g.skill for g in result.gaps] == ["AWS"]


def test_skills_only_top_n():
    resume = {"skills_all": []}
    jobs = [{"id": 1, "skills": ["AWS", "Go"]}, {"id": 2, "skills": ["AWS"]}]

    result = compute_market_gaps(resume, jobs, [], top_n=1)

    assert [g.skill for g in result.gaps] == ["AWS"]
