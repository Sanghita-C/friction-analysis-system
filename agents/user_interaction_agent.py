import json
import logging
import os
from datetime import datetime
from pathlib import Path

import anthropic
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")

# ── Paths ────────────────────────────────────────────────────────────────────
INPUT_FILE   = Path(__file__).parent.parent / "output" / "clickstream_friction_groups.json"
PRODUCT_DOCS = Path(__file__).parent.parent / "data" / "PRODUCT_DOCUMENTATION.md"
LOG_FILE     = Path(__file__).parent.parent / "output" / "logs" / "user_interaction_agent.log"
OUTPUT_FILE  = Path(__file__).parent.parent / "output" / "user_interaction_output.json"
LOG_FILE.parent.mkdir(parents=True, exist_ok=True)

# ── Logging ──────────────────────────────────────────────────────────────────
logger = logging.getLogger("user_interaction_agent")
logger.setLevel(logging.DEBUG)

_file_handler = logging.FileHandler(LOG_FILE, mode="w", encoding="utf-8")
_file_handler.setLevel(logging.DEBUG)
_file_handler.setFormatter(logging.Formatter("%(asctime)s  %(levelname)-8s  %(message)s"))

_console_handler = logging.StreamHandler()
_console_handler.setLevel(logging.DEBUG)
_console_handler.setFormatter(logging.Formatter("%(asctime)s  %(levelname)-8s  %(message)s"))

logger.addHandler(_file_handler)
logger.addHandler(_console_handler)


def log_divider(label: str = ""):
    line = "─" * 70
    msg = f"\n{line}\n  {label}\n{line}" if label else f"\n{line}"
    logger.debug(msg)


def log_json(label: str, data):
    logger.debug(f"{label}:\n{json.dumps(data, indent=2)}")


# ── System prompt ────────────────────────────────────────────────────────────
def build_system_prompt(product_docs: str) -> str:
    return f"""You are the User Interaction Agent in a Friction Analysis System for a QuickBooks-like product.

You receive pre-processed clickstream friction groups — clusters of user sessions where friction
was detected (repeated errors, high attempt counts, failed form submissions).

Your job is to analyse each friction group and produce a structured output that:
1. Names and summarises the friction issue clearly from a user perspective
2. Maps it to the correct product funnel and step using the product documentation
3. Assesses the business impact and likely user experience
4. Provides a concrete UX/product recommendation

For each friction group, produce one issue object following this exact schema:
{{
  "issue_name": "short descriptive name from the user's perspective",
  "issue_summary": "one sentence — what the user experiences",
  "page_url": "",
  "event_name": "",
  "timeframe": {{
    "start": "ISO timestamp",
    "end": "ISO timestamp",
    "duration_minutes": number
  }},
  "analysis": "explain what the friction pattern shows about the user experience — what they tried, what went wrong, what they likely felt",
  "recommendation": "concrete UX or product fix",
  "impact_assessment": {{
    "users_affected": number or "unknown",
    "sessions_affected": number,
    "affected_funnel": "",
    "affected_step": "",
    "business_criticality_hint": "",
    "likely_user_side_impact": ""
  }}
}}

Wrap your final JSON array in <output> tags:
<output>
[ ... ]
</output>

--- PRODUCT DOCUMENTATION ---
{product_docs}
"""


# ── Agent ─────────────────────────────────────────────────────────────────────
def run_user_interaction_agent() -> list[dict]:
    client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))

    friction_groups = json.loads(INPUT_FILE.read_text())
    product_docs    = PRODUCT_DOCS.read_text()

    log_divider("USER INTERACTION AGENT STARTING")
    logger.info(f"Run started at {datetime.now().isoformat()}")
    logger.info(f"Friction groups loaded: {len(friction_groups)} group(s)")
    log_json("Input friction groups", friction_groups)

    user_message = (
        "Analyse the following clickstream friction groups and produce the structured output.\n\n"
        f"Friction Groups:\n{json.dumps(friction_groups, indent=2)}"
    )

    log_divider("CLAUDE API CALL")
    logger.debug("Sending friction groups + product docs to Claude")

    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4096,
        system=build_system_prompt(product_docs),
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

    # Extract output
    if "<output>" not in raw:
        logger.error("No <output> tag found in Claude response")
        return []

    json_str = raw.split("<output>")[1].split("</output>")[0].strip()
    issues   = json.loads(json_str)

    log_divider("FINAL PARSED OUTPUT")
    log_json("User Interaction Agent output", issues)
    logger.info(f"User Interaction Agent completed — {len(issues)} issue(s) found")

    return issues


# ── Entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    issues = run_user_interaction_agent()

    OUTPUT_FILE.write_text(json.dumps(issues, indent=2))
    logger.info(f"Output written to: {OUTPUT_FILE}")

    print("\n── User Interaction Agent Output ────────────────────────────────")
    print(json.dumps(issues, indent=2))
    print(f"\nFull trace → {LOG_FILE}")
    print(f"Final output → {OUTPUT_FILE}")
