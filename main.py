"""
main.py — Friction Analysis System Orchestrator
-------------------------------------------------
Runs the full 7-stage pipeline end-to-end with a shared state object.

Pipeline:
  Stage 1 (parallel)
    Branch A  — Error Agent
    Branch B  — Clickstream Pipeline → User Interaction Agent
  Stage 2  — Correlation Engine
  Stage 3  — Correlation Summarizer Agent
  Stage 4  — Prioritization Layer
  Stage 5  — Code Analysis Agent        (High-priority groups only)
  Stage 6  — Recommendation Layer

All intermediate outputs are written to output/ as debug artifacts.
The shared `state` dict is threaded through every stage in-memory.
"""

import json
import logging
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

# ── Stage imports ─────────────────────────────────────────────────────────────
from agents.error_agent                 import run_error_agent
from engine.clickstream_processor       import run_pipeline as run_clickstream
from agents.user_interaction_agent      import run_user_interaction_agent
from engine.correlation_engine          import run_correlation_engine
from agents.correlation_summarizer_agent import run_correlation_summarizer_agent
from engine.prioritization_layer        import run_prioritization_layer
from agents.code_analysis_agent         import run_code_analysis_agent
from agents.recommendation_layer        import run_recommendation_layer

# ── Paths ─────────────────────────────────────────────────────────────────────
OUTPUT_DIR = Path(__file__).parent / "output"
OUTPUT_DIR.mkdir(exist_ok=True)
(OUTPUT_DIR / "logs").mkdir(exist_ok=True)

INTERMEDIATE_FILES = {
    "error_agent":            OUTPUT_DIR / "error_agent_output.json",
    "clickstream":            OUTPUT_DIR / "clickstream_friction_groups.json",
    "user_interaction":       OUTPUT_DIR / "user_interaction_output.json",
    "correlation":            OUTPUT_DIR / "correlation_output.json",
    "correlation_summarizer": OUTPUT_DIR / "correlation_summarizer_output.json",
    "prioritization":         OUTPUT_DIR / "prioritization_output.json",
    "code_analysis":          OUTPUT_DIR / "code_analysis_output.json",
    "recommendation":         OUTPUT_DIR / "recommendation_output.json",
}

# ── Logging ───────────────────────────────────────────────────────────────────
LOG_FILE = OUTPUT_DIR / "logs" / "pipeline.log"

logger = logging.getLogger("main")
logger.setLevel(logging.DEBUG)

_fh = logging.FileHandler(LOG_FILE, mode="w", encoding="utf-8")
_fh.setLevel(logging.DEBUG)
_fh.setFormatter(logging.Formatter("%(asctime)s  %(levelname)-8s  %(name)-30s  %(message)s"))

_ch = logging.StreamHandler()
_ch.setLevel(logging.INFO)
_ch.setFormatter(logging.Formatter("%(asctime)s  %(levelname)-8s  %(message)s"))

logger.addHandler(_fh)
logger.addHandler(_ch)


def _banner(label: str) -> None:
    line = "═" * 70
    logger.info(f"\n{line}\n  {label}\n{line}")


def _write(key: str, data: list) -> None:
    """Write stage output to its intermediate file and log it."""
    path = INTERMEDIATE_FILES[key]
    path.write_text(json.dumps(data, indent=2))
    logger.debug(f"[state] wrote {key} → {path}  ({len(data)} item(s))")


# ── Branch runners ─────────────────────────────────────────────────────────────
def _run_error_branch() -> list[dict]:
    """Branch A: Error Agent (tool-use loop against Prometheus + Telemetry MCPs)."""
    logger.info("[Branch A] Error Agent starting")
    result = run_error_agent()
    _write("error_agent", result)
    logger.info(f"[Branch A] Error Agent done — {len(result)} issue(s)")
    return result


def _run_ui_branch() -> list[dict]:
    """Branch B: Clickstream Pipeline → User Interaction Agent."""
    logger.info("[Branch B] Clickstream pipeline starting")
    friction_groups = run_clickstream()
    _write("clickstream", friction_groups)
    logger.info(f"[Branch B] Clickstream done — {len(friction_groups)} friction group(s)")

    logger.info("[Branch B] User Interaction Agent starting")
    result = run_user_interaction_agent()
    _write("user_interaction", result)
    logger.info(f"[Branch B] User Interaction Agent done — {len(result)} issue(s)")
    return result


# ── Main orchestrator ─────────────────────────────────────────────────────────
def main() -> dict:
    state: dict = {}
    start_time = datetime.now()

    _banner(f"FRICTION ANALYSIS SYSTEM — {start_time.isoformat()}")

    # ── Stage 1: Parallel branches ────────────────────────────────────────────
    _banner("STAGE 1 — Error Agent  ||  Clickstream + UI Agent  (parallel)")

    with ThreadPoolExecutor(max_workers=2) as pool:
        future_error = pool.submit(_run_error_branch)
        future_ui    = pool.submit(_run_ui_branch)

        try:
            state["error_issues"] = future_error.result()
        except Exception as exc:
            logger.error(f"[Branch A] Error Agent failed: {exc}", exc_info=True)
            sys.exit(1)

        try:
            state["ui_issues"] = future_ui.result()
        except Exception as exc:
            logger.error(f"[Branch B] UI branch failed: {exc}", exc_info=True)
            sys.exit(1)

    logger.info(
        f"Stage 1 complete — "
        f"{len(state['error_issues'])} error issue(s), "
        f"{len(state['ui_issues'])} UI issue(s)"
    )

    # ── Stage 2: Correlation Engine ───────────────────────────────────────────
    _banner("STAGE 2 — Correlation Engine")
    state["correlated_groups"] = run_correlation_engine()
    _write("correlation", state["correlated_groups"])
    logger.info(f"Stage 2 complete — {len(state['correlated_groups'])} correlated group(s)")

    # ── Stage 3: Correlation Summarizer ──────────────────────────────────────
    _banner("STAGE 3 — Correlation Summarizer Agent")
    state["summarized_groups"] = run_correlation_summarizer_agent()
    _write("correlation_summarizer", state["summarized_groups"])
    logger.info(f"Stage 3 complete — {len(state['summarized_groups'])} summarized group(s)")

    # ── Stage 4: Prioritization Layer ─────────────────────────────────────────
    _banner("STAGE 4 — Prioritization Layer")
    state["prioritized_groups"] = run_prioritization_layer()
    _write("prioritization", state["prioritized_groups"])

    high  = [g for g in state["prioritized_groups"] if g.get("summary", {}).get("priority_tag") == "High"]
    med   = [g for g in state["prioritized_groups"] if g.get("summary", {}).get("priority_tag") == "Medium"]
    low   = [g for g in state["prioritized_groups"] if g.get("summary", {}).get("priority_tag") == "Low"]
    logger.info(
        f"Stage 4 complete — "
        f"High={len(high)}  Medium={len(med)}  Low={len(low)}"
    )

    # ── Stage 5: Code Analysis (High priority only) ───────────────────────────
    requires_analysis = [
        g for g in state["prioritized_groups"]
        if g.get("routing", {}).get("requires_code_analysis")
    ]

    if requires_analysis:
        _banner(f"STAGE 5 — Code Analysis Agent  ({len(requires_analysis)} group(s))")
        state["code_analysed_groups"] = run_code_analysis_agent()
        _write("code_analysis", state["code_analysed_groups"])
        logger.info(f"Stage 5 complete — {len(state['code_analysed_groups'])} group(s) analysed")
    else:
        _banner("STAGE 5 — Code Analysis Agent  (skipped — no High-priority groups)")
        # Pass prioritization output through so Stage 6 always has code_analysis_output.json
        state["code_analysed_groups"] = state["prioritized_groups"]
        _write("code_analysis", state["code_analysed_groups"])
        logger.info("Stage 5 skipped — prioritization output forwarded to code_analysis_output.json")

    # ── Stage 6: Recommendation Layer ────────────────────────────────────────
    _banner("STAGE 6 — Recommendation Layer")
    state["tickets"] = run_recommendation_layer()
    _write("recommendation", state["tickets"])
    logger.info(f"Stage 6 complete — {len(state['tickets'])} ticket(s) generated")

    # ── Summary ───────────────────────────────────────────────────────────────
    elapsed = (datetime.now() - start_time).total_seconds()
    _banner(f"PIPELINE COMPLETE — {elapsed:.1f}s")

    print("\n" + "─" * 70)
    print("  FRICTION ANALYSIS SYSTEM — RESULTS")
    print("─" * 70)
    print(f"\n  Issues found:    {len(state['error_issues'])} backend  |  {len(state['ui_issues'])} UI")
    print(f"  Groups created:  {len(state['correlated_groups'])} correlated  →  {len(state['prioritized_groups'])} prioritized")
    print(f"  Tickets:         {len(state['tickets'])} generated\n")

    for ticket in state["tickets"]:
        tag   = ticket.get("priority_tag", "")
        team  = ticket.get("team", "")
        tid   = ticket.get("ticket_id", "")
        summ  = ticket.get("issue_summary", "")
        print(f"  [{tid}]  {team:<12}  {tag:<8}  {summ}")

    print(f"\n  Jira log  → {OUTPUT_DIR / 'logs' / 'jira.log'}")
    print(f"  Pipeline  → {LOG_FILE}")
    print(f"  Output    → {INTERMEDIATE_FILES['recommendation']}")
    print("─" * 70 + "\n")

    return state


# ── Entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    main()
