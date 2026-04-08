"""
Recommendation Layer
---------------------
Final step in the pipeline. Generates actionable Jira-style tickets for each
correlated issue group. Routing rules determine which teams receive tickets.
Claude writes the ticket content (analysis, replication steps, recommendation).

Routing Rules:
  ui_behaviour_only    → Product ticket only
  backend_logs_missing → Engineering ticket (improve error logging)
  user_tracking_missing → Data ticket (improve event tracking)
  standard (both sides) → Up to 3 tickets: Engineering + Product + Data

Max 3 tickets per issue (one per team).
All tickets also written to output/logs/jira.log.

Input:  output/code_analysis_output.json
Output: output/recommendation_output.json
        output/logs/jira.log
"""

import json
import logging
import os
import uuid
from datetime import datetime
from pathlib import Path

import anthropic
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")

# ── Paths ────────────────────────────────────────────────────────────────────
INPUT_FILE   = Path(__file__).parent.parent / "output" / "code_analysis_output.json"
LOG_FILE     = Path(__file__).parent.parent / "output" / "logs" / "recommendation_layer.log"
JIRA_LOG     = Path(__file__).parent.parent / "output" / "logs" / "jira.log"
OUTPUT_FILE  = Path(__file__).parent.parent / "output" / "recommendation_output.json"
LOG_FILE.parent.mkdir(parents=True, exist_ok=True)

# ── Logging ──────────────────────────────────────────────────────────────────
logger = logging.getLogger("recommendation_layer")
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


# ── Routing logic ─────────────────────────────────────────────────────────────
def _determine_teams(diagnostic_flags: dict, has_code_analysis: bool) -> list[str]:
    """
    Return the list of teams that should receive a ticket for this issue.
    Max 3 teams: Engineering, Product, Data.
    """
    ui_only           = diagnostic_flags.get("ui_behaviour_only", False)
    logs_missing      = diagnostic_flags.get("backend_logs_missing", False)
    tracking_missing  = diagnostic_flags.get("user_tracking_missing", False)

    if ui_only:
        return ["Product"]

    if logs_missing:
        return ["Engineering"]

    if tracking_missing:
        return ["Data"]

    # Standard — both sides present
    teams = ["Engineering", "Product"]
    if tracking_missing or not diagnostic_flags.get("user_tracking_missing", True):
        teams.append("Data")

    return teams[:3]


# ── System prompt ─────────────────────────────────────────────────────────────
def build_system_prompt() -> str:
    return """You are the Recommendation Layer in a Friction Analysis System.

You receive a fully analysed issue group containing:
- UI friction signals (user behaviour)
- Backend error signals (API failures, telemetry)
- A synthesised summary with scores and priority
- Code analysis with exact root cause and file-level fix (if available)
- A list of teams that should receive tickets

Generate one ticket per team. Each ticket must be complete, actionable, and
tailored to its team's perspective:

  Engineering ticket — technical root cause, specific files/functions to fix,
                       code-level recommendation, replication via API/code
  Product ticket     — user experience impact, UX fix recommendation,
                       replication via UI steps the user took
  Data ticket        — what tracking is missing or broken, what events/properties
                       should be added or fixed, why it matters for future analysis

Priority rules per ticket:
- Engineering and Product tickets inherit the overall issue priority_tag.
- Data tickets that are purely about improving instrumentation or event tracking
  (e.g. adding missing events, fixing tracking gaps) should be capped at:
    Medium — if the overall issue priority is High
    Low    — if the overall issue priority is Medium or Low
  The rationale: instrumentation improvements are valuable but do not fix the
  user-facing problem. They should not compete with the actual fix for attention.
- Only assign High to a Data ticket if the data gap is itself directly causing
  the inability to diagnose or respond to a critical ongoing incident.

Each ticket must follow this exact schema:
{
  "ticket_id": "auto-generated UUID",
  "priority_tag": "",
  "team": "Engineering | Product | Data",
  "issue_summary": "one sentence — tailored to the team's perspective",
  "issue_reference_id": "funnel_name::funnel_step",
  "issue_analysis": "detailed analysis from this team's angle",
  "replication_steps": "step-by-step instructions to reproduce the issue",
  "recommendation": "concrete, actionable recommendation for this team"
}

Return a JSON array of tickets (one per team).
Wrap in <output> tags:
<output>
[ ... ]
</output>
"""


# ── Claude ticket generation ──────────────────────────────────────────────────
def generate_tickets(client: anthropic.Anthropic, group: dict, teams: list[str]) -> list[dict]:
    summary       = group.get("summary", {})
    code_analysis = summary.get("code_analysis", {})

    context = {
        "funnel_name":        group.get("funnel_name"),
        "funnel_step":        group.get("funnel_step"),
        "priority_tag":       summary.get("priority_tag"),
        "overall_summary":    summary.get("overall_issue_summary"),
        "impact_summary":     summary.get("impact_metric_summary"),
        "recommendations":    summary.get("recommendation_summary"),
        "scores":             summary.get("scores"),
        "ui_issues":          group.get("ui_issues", []),
        "error_issues":       group.get("error_issues", []),
        "code_analysis":      code_analysis,
        "teams_to_ticket":    teams,
    }

    user_message = (
        f"Generate tickets for the following teams: {teams}\n\n"
        f"Issue context:\n{json.dumps(context, indent=2)}"
    )

    log_divider(f"CLAUDE API CALL — generating tickets for {teams}")

    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4096,
        system=build_system_prompt(),
        messages=[{"role": "user", "content": user_message}],
    )

    logger.debug(
        f"stop_reason={response.stop_reason}  "
        f"input_tokens={response.usage.input_tokens}  "
        f"output_tokens={response.usage.output_tokens}"
    )

    raw = response.content[0].text
    log_divider("CLAUDE RESPONSE")
    logger.debug(raw)

    if "<output>" not in raw:
        logger.error("No <output> tag found")
        return []

    json_str = raw.split("<output>")[1].split("</output>")[0].strip()
    tickets  = json.loads(json_str)

    # Assign UUIDs and stamp priority
    for ticket in tickets:
        ticket["ticket_id"]   = f"FRIC-{str(uuid.uuid4())[:8].upper()}"
        ticket["priority_tag"] = summary.get("priority_tag", "Medium")

    return tickets


# ── Jira log writer ───────────────────────────────────────────────────────────
def write_jira_log(tickets: list[dict]):
    with open(JIRA_LOG, "a", encoding="utf-8") as f:
        f.write(f"\n{'═' * 70}\n")
        f.write(f"  Run: {datetime.now().isoformat()}\n")
        f.write(f"{'═' * 70}\n\n")
        for ticket in tickets:
            f.write(f"Ticket ID    : {ticket['ticket_id']}\n")
            f.write(f"Team         : {ticket['team']}\n")
            f.write(f"Priority     : {ticket['priority_tag']}\n")
            f.write(f"Reference    : {ticket['issue_reference_id']}\n")
            f.write(f"Summary      : {ticket['issue_summary']}\n")
            f.write(f"\nAnalysis:\n{ticket['issue_analysis']}\n")
            f.write(f"\nReplication Steps:\n{ticket['replication_steps']}\n")
            f.write(f"\nRecommendation:\n{ticket['recommendation']}\n")
            f.write(f"\n{'─' * 70}\n\n")
    logger.info(f"Tickets written to jira.log: {JIRA_LOG}")


# ── Main runner ───────────────────────────────────────────────────────────────
def run_recommendation_layer() -> list[dict]:
    client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))
    groups = json.loads(INPUT_FILE.read_text())

    log_divider("RECOMMENDATION LAYER STARTING")
    logger.info(f"Run started at {datetime.now().isoformat()}")
    logger.info(f"Groups to process: {len(groups)}")

    all_tickets = []

    for group in groups:
        diagnostic_flags  = group.get("diagnostic_flags", {})
        has_code_analysis = bool(group.get("summary", {}).get("code_analysis"))
        teams             = _determine_teams(diagnostic_flags, has_code_analysis)

        logger.info(
            f"'{group['funnel_name']}::{group['funnel_step']}' → "
            f"teams={teams}  priority={group.get('summary', {}).get('priority_tag')}"
        )

        tickets = generate_tickets(client, group, teams)
        all_tickets.extend(tickets)

        logger.info(f"Generated {len(tickets)} ticket(s) for this group")

    write_jira_log(all_tickets)
    logger.info(f"Recommendation Layer completed — {len(all_tickets)} total ticket(s)")
    return all_tickets


# ── Entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    tickets = run_recommendation_layer()

    OUTPUT_FILE.write_text(json.dumps(tickets, indent=2))
    logger.info(f"Output written to: {OUTPUT_FILE}")

    print("\n── Recommendation Layer Output ───────────────────────────────────")
    for t in tickets:
        print(f"\n  [{t['ticket_id']}] {t['team']} — {t['priority_tag']}")
        print(f"  {t['issue_summary']}")
    print(f"\nJira log  → {JIRA_LOG}")
    print(f"Output    → {OUTPUT_FILE}")
