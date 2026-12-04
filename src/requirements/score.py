"""
Fixed, a-priori rubric that turns requirement judgments into a fit score.

The rubric is chosen up front (not tuned on benchmark data) so benchmark
results on it are honest:
- must-have requirements weigh 2, nice-to-haves 1;
- met earns full credit, partial half, gap none;
- any must-have gap caps the score, tighter with each extra gap.
"""
from src.schemas import Requirement, RequirementJudgment

KIND_WEIGHT = {"must": 2.0, "nice": 1.0}
STATUS_CREDIT = {"met": 1.0, "partial": 0.5, "gap": 0.0}
FIRST_GAP_CAP = 0.65
CAP_STEP = 0.15
CAP_FLOOR = 0.2


def must_have_cap(must_have_gaps: int) -> float:
    """Maximum score allowed with this many must-have gaps (1.0 when there are none)."""
    if must_have_gaps <= 0:
        return 1.0
    return max(CAP_FLOOR, FIRST_GAP_CAP - CAP_STEP * (must_have_gaps - 1))


def score_requirements(
    requirements: list[Requirement], judgments: list[RequirementJudgment]
) -> tuple[float, int]:
    """
    Score judgments against requirements.

    A requirement with no judgment counts as a gap. Returns
    (fit_score in [0, 1], number of must-have gaps). With no requirements
    the score is 0.0.
    """
    by_id = {j.requirement_id: j for j in judgments}
    total = earned = 0.0
    must_gaps = 0
    for req in requirements:
        weight = KIND_WEIGHT[req.kind]
        status = by_id[req.id].status if req.id in by_id else "gap"
        total += weight
        earned += weight * STATUS_CREDIT[status]
        if req.kind == "must" and status == "gap":
            must_gaps += 1
    if total == 0:
        return 0.0, 0
    return round(min(earned / total, must_have_cap(must_gaps)), 4), must_gaps
