"""
Prioritization Layer
----------------------
Assigns a priority tag (High / Medium / Low) to each correlated issue group
using a weighted average of the five scoring dimensions from the Summarizer.

Weights:
  user_blocking_score        30%  — does it stop users completing their task?
  business_criticality_score 30%  — how critical is the affected funnel step?
  technical_severity_score   20%  — severity of the backend failure
  behavioural_severity_score 15%  — intensity of observed friction behaviour
  users_impacted (normalised)  5%  — raw count normalised to 1-10 (capped at 100)

Thresholds:
  High   >= 7.0  → forwarded to Code Analysis Agent
  Medium >= 4.0  → goes directly to Recommendation Layer
  Low    <  4.0  → goes directly to Recommendation Layer

Input:  output/correlation_summarizer_output.json
Output: output/prioritization_output.json
"""

import json
import logging
from pathlib import Path

INPUT_FILE  = Path(__file__).parent.parent / "output" / "correlation_summarizer_output.json"
OUTPUT_FILE = Path(__file__).parent.parent / "output" / "prioritization_output.json"

logger = logging.getLogger("prioritization_layer")

WEIGHTS = {
    "user_blocking_score":        0.30,
    "business_criticality_score": 0.30,
    "technical_severity_score":   0.20,
    "behavioural_severity_score": 0.15,
    "users_impacted_normalised":  0.05,
}


def _normalise_users_impacted(raw: int | float) -> float:
    """Scale raw user count to 1–10 (capped at 100 users = 10)."""
    return min(raw / 10.0, 10.0)


def _weighted_score(scores: dict) -> float:
    values = {
        "user_blocking_score":        scores.get("user_blocking_score", 0),
        "business_criticality_score": scores.get("business_criticality_score", 0),
        "technical_severity_score":   scores.get("technical_severity_score", 0),
        "behavioural_severity_score": scores.get("behavioural_severity_score", 0),
        "users_impacted_normalised":  _normalise_users_impacted(scores.get("users_impacted", 0)),
    }
    return sum(values[k] * WEIGHTS[k] for k in WEIGHTS)


def _priority_tag(weighted_avg: float) -> str:
    if weighted_avg >= 7.0:
        return "High"
    elif weighted_avg >= 4.0:
        return "Medium"
    return "Low"


def run_prioritization_layer() -> list[dict]:
    logger.info("Prioritization Layer starting")

    groups = json.loads(INPUT_FILE.read_text())
    logger.info(f"Loaded {len(groups)} group(s) to prioritise")

    prioritized = []

    for group in groups:
        scores       = group.get("summary", {}).get("scores", {})
        weighted_avg = round(_weighted_score(scores), 2)
        tag          = _priority_tag(weighted_avg)

        group["summary"]["priority_tag"]    = tag
        group["summary"]["weighted_score"]  = weighted_avg
        group["summary"]["score_breakdown"] = {
            "user_blocking_score":        scores.get("user_blocking_score"),
            "business_criticality_score": scores.get("business_criticality_score"),
            "technical_severity_score":   scores.get("technical_severity_score"),
            "behavioural_severity_score": scores.get("behavioural_severity_score"),
            "users_impacted_normalised":  round(_normalise_users_impacted(scores.get("users_impacted", 0)), 2),
            "weighted_average":           weighted_avg,
        }
        group["routing"] = {
            "next_step":              "code_analysis_agent" if tag == "High" else "recommendation_layer",
            "requires_code_analysis": tag == "High",
        }

        prioritized.append(group)
        logger.info(
            f"'{group['funnel_name']}::{group['funnel_step']}' → "
            f"weighted_score={weighted_avg}  priority={tag}  "
            f"next={group['routing']['next_step']}"
        )

    logger.info(f"Prioritization complete — {len(prioritized)} group(s) tagged")
    return prioritized


# ── Entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG, format="%(asctime)s  %(levelname)-8s  %(message)s")
    results = run_prioritization_layer()

    OUTPUT_FILE.write_text(json.dumps(results, indent=2))
    logger.info(f"Output written to: {OUTPUT_FILE}")

    print("\n── Prioritization Layer Output ───────────────────────────────────")
    for g in results:
        print(
            f"  {g['funnel_name']}::{g['funnel_step']}\n"
            f"    score_breakdown : {g['summary']['score_breakdown']}\n"
            f"    priority_tag    : {g['summary']['priority_tag']}\n"
            f"    next_step       : {g['routing']['next_step']}\n"
        )
    print(f"Output → {OUTPUT_FILE}")
