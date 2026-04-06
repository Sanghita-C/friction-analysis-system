"""
Correlation Summarizer Agent
------------------------------
For each correlated group from the Correlation Engine, this agent calls Claude
to synthesise the combined UI + backend signals into a structured summary with
scores across five dimensions.

This is the first agent that sees both sides together — it reasons across the
full picture to produce a single coherent summary per issue group.

Input:  output/correlation_output.json
Output: output/correlation_summarizer_output.json
"""

import json
import logging
import os
from datetime import datetime
from pathlib import Path

import anthropic
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")

# ── Paths ────────────────────────────────────────────────────────────────────
INPUT_FILE  = Path(__file__).parent.parent / "output" / "correlation_output.json"
LOG_FILE    = Path(__file__).parent.parent / "output" / "logs" / "correlation_summarizer_agent.log"
OUTPUT_FILE = Path(__file__).parent.parent / "output" / "correlation_summarizer_output.json"
LOG_FILE.parent.mkdir(parents=True, exist_ok=True)

# ── Logging ──────────────────────────────────────────────────────────────────
logger = logging.getLogger("correlation_summarizer_agent")
logger.setLevel(logging.DEBUG)

_fh = logging.FileHandler(LOG_FILE, mode="w", encoding="utf-8")
_fh.setLevel(logging.DEBUG)
_fh.setFormatter(logging.Formatter("%(asctime)s  %(levelname)-8s  %(message)s"))

_ch = logging.StreamHandler()
_ch.setLevel(logging.DEBUG)
_ch.setFormatter(logging.Formatter("%(asctime)s  %(levelname)-8s  %(message)s"))

logger.addHandler(_fh)
logger.addHandler(_ch)


def log_divider(label: str = ""):
    line = "─" * 70
    msg = f"\n{line}\n  {label}\n{line}" if label else f"\n{line}"
    logger.debug(msg)


def log_json(label: str, data):
    logger.debug(f"{label}:\n{json.dumps(data, indent=2)}")


# ── System prompt ────────────────────────────────────────────────────────────
SYSTEM_PROMPT = """You are the Correlation Summarizer Agent in a Friction Analysis System.

You receive a correlated issue group that contains:
- ui_issues    — behavioural friction signals from clickstream analysis
- error_issues — backend API failure signals from telemetry and trace analysis
- diagnostic_flags — whether signals are missing on either side

Your job is to synthesise both sides into a single coherent summary and produce
five scores (all on a scale of 1–10) that will feed into the Prioritization Layer.

Scoring guidance:
- users_impacted:             raw count of affected users (not a 1-10 score — use actual number)
- user_blocking_score:        1 = minor inconvenience, 10 = complete task blocker with no workaround
- technical_severity_score:   1 = cosmetic/warning, 10 = data loss / critical service down
- behavioural_severity_score: 1 = single confused click, 10 = repeated failures + session abandonment
- business_criticality_score: 1 = low-traffic edge case, 10 = core funnel / revenue-critical step

Use the diagnostic_flags to set the boolean summary fields:
- ui_behaviour_related:   true only if there are NO error_issues (pure UX friction)
- backend_logs_missing:   true if ui_issues exist but no error_issues
- user_tracking_missing:  true if error_issues exist but no ui_issues
- dependency_related:     true if the error analysis suggests an upstream service dependency caused this

Return one output object per correlated group using this exact schema:
{
  "funnel_name": "",
  "funnel_step": "",
  "group_timeframe": { "start": "", "end": "" },
  "service_hints": [],
  "ui_issues": [],
  "error_issues": [],
  "summary": {
    "overall_issue_summary": "2-3 sentence synthesis combining both the backend failure and user experience",
    "recommendation_summary": ["prioritised list", "of concrete recommendations", "combining both sides"],
    "ui_behaviour_related": false,
    "backend_logs_missing": false,
    "user_tracking_missing": false,
    "dependency_related": false,
    "impact_metric_summary": "one sentence quantifying the combined impact",
    "scores": {
      "users_impacted": 0,
      "user_blocking_score": 0,
      "technical_severity_score": 0,
      "behavioural_severity_score": 0,
      "business_criticality_score": 0
    }
  }
}

Wrap your final JSON array in <output> tags:
<output>
[ ... ]
</output>
"""


# ── Agent ─────────────────────────────────────────────────────────────────────
def run_correlation_summarizer_agent() -> list[dict]:
    client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))

    correlated_groups = json.loads(INPUT_FILE.read_text())

    log_divider("CORRELATION SUMMARIZER AGENT STARTING")
    logger.info(f"Run started at {datetime.now().isoformat()}")
    logger.info(f"Correlated groups loaded: {len(correlated_groups)}")
    log_json("Input correlated groups", correlated_groups)

    user_message = (
        "Synthesise the following correlated issue groups into structured summaries "
        "with scores.\n\n"
        f"Correlated Groups:\n{json.dumps(correlated_groups, indent=2)}"
    )

    log_divider("CLAUDE API CALL")
    logger.debug("Sending correlated groups to Claude for synthesis")

    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4096,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_message}],
    )

    logger.debug(
        f"stop_reason={response.stop_reason}  "
        f"input_tokens={response.usage.input_tokens}  "
        f"output_tokens={response.usage.output_tokens}"
    )

    log_divider("CLAUDE RESPONSE")
    raw = response.content[0].text
    logger.debug(f"Full response:\n{raw}")

    if "<output>" not in raw:
        logger.error("No <output> tag found in Claude response")
        return []

    json_str = raw.split("<output>")[1].split("</output>")[0].strip()
    results  = json.loads(json_str)

    log_divider("FINAL PARSED OUTPUT")
    log_json("Correlation Summarizer output", results)
    logger.info(f"Completed — {len(results)} summarised group(s)")

    return results


# ── Entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    results = run_correlation_summarizer_agent()

    OUTPUT_FILE.write_text(json.dumps(results, indent=2))
    logger.info(f"Output written to: {OUTPUT_FILE}")

    print("\n── Correlation Summarizer Output ────────────────────────────────")
    print(json.dumps(results, indent=2))
    print(f"\nFull trace → {LOG_FILE}")
    print(f"Final output → {OUTPUT_FILE}")
