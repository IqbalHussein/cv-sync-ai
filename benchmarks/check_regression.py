"""
Regression gate for CI: fail when benchmark metrics drop below fixed thresholds.

Usage:
    python -m benchmarks.run_benchmark --no-semantic --out ci.md --json ci.json
    python -m benchmarks.check_regression ci.json

Thresholds are the committed benchmarks/RESULTS.md values minus a margin:
- CVSyncAI extraction F1 must be at least 0.97 (committed: 98.7%).
- The best non-semantic ranker's NDCG@5 must be at least 0.903 (committed best:
  TF-IDF cosine at 0.923, minus 0.02).

Exit code 0 when every check passes, 1 otherwise.
"""
import argparse
import json
import sys

MIN_EXTRACTION_F1 = 0.97
MIN_BEST_NON_SEMANTIC_NDCG = 0.903

EXTRACTION_SYSTEM = "spaCy EntityRuler (CVSyncAI)"
NON_SEMANTIC_RANKERS = (
    "Skill Jaccard (keyword baseline)",
    "TF-IDF cosine (text baseline)",
    "Weighted skills only",
)


def check(metrics: dict) -> tuple[list[str], list[str]]:
    """Return (report lines, failure messages) for a run_benchmark --json payload."""
    report, failures = [], []

    try:
        f1 = metrics["extraction"][EXTRACTION_SYSTEM]["f1"]
    except KeyError:
        failures.append(f"extraction metrics for '{EXTRACTION_SYSTEM}' are missing")
    else:
        report.append(f"extraction F1: {f1:.4f} (minimum {MIN_EXTRACTION_F1})")
        if f1 < MIN_EXTRACTION_F1:
            failures.append(f"extraction F1 {f1:.4f} is below {MIN_EXTRACTION_F1}")

    systems = metrics.get("ranking", {}).get("systems", {})
    missing = [name for name in NON_SEMANTIC_RANKERS if name not in systems]
    if missing:
        failures.append(f"ranking metrics missing for: {', '.join(missing)}")
    else:
        scores = {name: systems[name]["ndcg"] for name in NON_SEMANTIC_RANKERS}
        best = max(scores, key=scores.get)
        report.append(f"best non-semantic NDCG@5: {scores[best]:.3f} ({best}; minimum {MIN_BEST_NON_SEMANTIC_NDCG})")
        if scores[best] < MIN_BEST_NON_SEMANTIC_NDCG:
            failures.append(f"best non-semantic NDCG@5 {scores[best]:.3f} is below {MIN_BEST_NON_SEMANTIC_NDCG}")

    return report, failures


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Check benchmark metrics against regression thresholds")
    parser.add_argument("metrics", help="JSON written by run_benchmark --json")
    args = parser.parse_args(argv)

    with open(args.metrics, encoding="utf-8") as f:
        metrics = json.load(f)
    report, failures = check(metrics)
    for line in report:
        print(line)
    for message in failures:
        print(f"FAIL: {message}", file=sys.stderr)
    if failures:
        return 1
    print("Benchmark regression check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
