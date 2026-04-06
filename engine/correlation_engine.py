"""
Correlation Engine
-------------------
Rule-based engine that joins Error Agent output and User Interaction Agent
output into correlated issue groups.

Correlation rule (from spec):
  Issues are grouped when they share the same funnel_name + funnel_step.
  Timeframe for the group spans the earliest start → latest end across
  all matched issues.

This is pure Python logic — no LLM call. The Correlation Engine is the
first point where backend signals and UI behaviour signals are combined.

Inputs:
  output/error_agent_output.json
  output/user_interaction_output.json

Output:
  output/correlation_output.json
"""

import json
import logging
from collections import defaultdict
from pathlib import Path

# ── Paths ────────────────────────────────────────────────────────────────────
ERROR_AGENT_OUTPUT = Path(__file__).parent.parent / "output" / "error_agent_output.json"
UI_AGENT_OUTPUT    = Path(__file__).parent.parent / "output" / "user_interaction_output.json"
OUTPUT_FILE        = Path(__file__).parent.parent / "output" / "correlation_output.json"

# ── Logging ──────────────────────────────────────────────────────────────────
logger = logging.getLogger("correlation_engine")


def _group_key(issue: dict) -> str | None:
    """Extract funnel::step key from an issue's impact_assessment."""
    ia     = issue.get("impact_assessment", {})
    funnel = ia.get("affected_funnel")
    step   = ia.get("affected_step")

    if not funnel or not step:
        logger.warning(f"Issue missing funnel/step — skipping: {issue.get('issue_name')}")
        return None

    return f"{funnel}::{step}"


def _merge_timeframe(issues: list[dict]) -> dict:
    """Span earliest start → latest end across all issues in the group."""
    starts, ends = [], []
    for issue in issues:
        tf = issue.get("timeframe", {})
        if tf.get("start"):
            starts.append(tf["start"])
        if tf.get("end"):
            ends.append(tf["end"])
    return {
        "start": min(starts) if starts else None,
        "end":   max(ends)   if ends   else None,
    }


def run_correlation_engine() -> list[dict]:
    logger.info("Correlation Engine starting")

    error_issues = json.loads(ERROR_AGENT_OUTPUT.read_text())
    ui_issues    = json.loads(UI_AGENT_OUTPUT.read_text())

    logger.info(f"Loaded {len(error_issues)} error issue(s), {len(ui_issues)} UI issue(s)")

    # ── Bucket both sets by funnel::step ─────────────────────────────────────
    buckets: dict[str, dict] = defaultdict(lambda: {"error_issues": [], "ui_issues": []})

    for issue in error_issues:
        key = _group_key(issue)
        if key:
            buckets[key]["error_issues"].append(issue)
            logger.debug(f"Error issue → bucket '{key}': {issue.get('issue_name')}")

    for issue in ui_issues:
        key = _group_key(issue)
        if key:
            buckets[key]["ui_issues"].append(issue)
            logger.debug(f"UI issue    → bucket '{key}': {issue.get('issue_name')}")

    # ── Build correlated groups ───────────────────────────────────────────────
    correlated_groups = []

    for key, bucket in buckets.items():
        funnel_name, funnel_step = key.split("::", 1)

        all_issues    = bucket["error_issues"] + bucket["ui_issues"]
        group_tf      = _merge_timeframe(all_issues)
        service_hints = list({
            i.get("service_name")
            for i in bucket["error_issues"]
            if i.get("service_name")
        })

        has_error = len(bucket["error_issues"]) > 0
        has_ui    = len(bucket["ui_issues"]) > 0

        group = {
            "funnel_name":     funnel_name,
            "funnel_step":     funnel_step,
            "group_timeframe": group_tf,
            "service_hints":   service_hints,
            "ui_issues": [
                {
                    "issue_name":        i.get("issue_name"),
                    "issue_summary":     i.get("issue_summary"),
                    "analysis":          i.get("analysis"),
                    "recommendation":    i.get("recommendation"),
                    "impact_assessment": i.get("impact_assessment"),
                }
                for i in bucket["ui_issues"]
            ],
            "error_issues": [
                {
                    "issue_name":        i.get("issue_name"),
                    "issue_summary":     i.get("issue_summary"),
                    "service_name":      i.get("service_name"),
                    "api_endpoint":      i.get("api_endpoint"),
                    "repository_name":   i.get("repository_name"),
                    "product_context":   i.get("product_context"),
                    "telemetry_outputs": i.get("telemetry_outputs"),
                    "analysis":          i.get("analysis"),
                    "recommendation":    i.get("recommendation"),
                    "impact_assessment": i.get("impact_assessment"),
                }
                for i in bucket["error_issues"]
            ],
            "diagnostic_flags": {
                "ui_behaviour_only":      has_ui and not has_error,
                "backend_logs_missing":   has_ui and not has_error,
                "user_tracking_missing":  has_error and not has_ui,
            },
        }

        correlated_groups.append(group)
        logger.info(
            f"Group '{key}' — "
            f"{len(bucket['error_issues'])} error issue(s), "
            f"{len(bucket['ui_issues'])} UI issue(s)"
        )

    # ── Warn on unmatched issues ──────────────────────────────────────────────
    error_keys = {_group_key(i) for i in error_issues} - {None}
    ui_keys    = {_group_key(i) for i in ui_issues}    - {None}
    unmatched  = error_keys.symmetric_difference(ui_keys)

    if unmatched:
        logger.warning(
            f"{len(unmatched)} funnel/step(s) only in one source (no cross-signal match): "
            f"{unmatched}"
        )

    logger.info(f"Correlation Engine completed — {len(correlated_groups)} group(s) produced")
    return correlated_groups


# ── Entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG, format="%(asctime)s  %(levelname)-8s  %(message)s")
    groups = run_correlation_engine()

    OUTPUT_FILE.write_text(json.dumps(groups, indent=2))
    logger.info(f"Output written to: {OUTPUT_FILE}")

    print("\n── Correlation Engine Output ─────────────────────────────────────")
    print(json.dumps(groups, indent=2))
    print(f"\nOutput → {OUTPUT_FILE}")
