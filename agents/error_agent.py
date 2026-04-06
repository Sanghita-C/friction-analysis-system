import json
import logging
import os
from datetime import datetime
from pathlib import Path

import anthropic
import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")

# ── Logging setup ──────────────────────────────────────────────────────────
LOG_FILE = Path(__file__).parent.parent / "output" / "logs" / "error_agent.log"
OUTPUT_FILE = Path(__file__).parent.parent / "output" / "error_agent_output.json"
LOG_FILE.parent.mkdir(parents=True, exist_ok=True)

logger = logging.getLogger("error_agent")
logger.setLevel(logging.DEBUG)

# File handler — full detail
_file_handler = logging.FileHandler(LOG_FILE, mode="w", encoding="utf-8")
_file_handler.setLevel(logging.DEBUG)
_file_handler.setFormatter(logging.Formatter("%(asctime)s  %(levelname)-8s  %(message)s"))

# Console handler — same detail so you can watch live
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


# ── MCP server endpoints ────────────────────────────────────────────────────
PROMETHEUS_URL = "http://localhost:8001/logs"
TELEMETRY_URL = "http://localhost:8002/traces"

# ── Product documentation ───────────────────────────────────────────────────
PRODUCT_DOCS_PATH = Path(__file__).parent.parent / "data" / "PRODUCT_DOCUMENTATION.md"

# ── Tool definitions exposed to Claude ─────────────────────────────────────
TOOLS = [
    {
        "name": "query_prometheus",
        "description": (
            "Query the Prometheus MCP for API log entries. "
            "Use this to discover which APIs are failing and how often. "
            "Returns raw log entries with timestamp, service, api, status_code, duration_ms, success."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "service":     {"type": "string",  "description": "Filter by service name"},
                "api":         {"type": "string",  "description": "Filter by API path e.g. 'POST /api/vendors'"},
                "status_code": {"type": "integer", "description": "Filter by HTTP status code"},
                "success":     {"type": "boolean", "description": "Filter by success flag"},
                "start_time":  {"type": "string",  "description": "ISO 8601 start timestamp"},
                "end_time":    {"type": "string",  "description": "ISO 8601 end timestamp"},
            },
        },
    },
    {
        "name": "query_telemetry",
        "description": (
            "Query the Telemetry MCP for distributed trace spans. "
            "Use this to get detailed error messages, stack trace fingerprints, and trace counts "
            "for a specific service and API. Returns grouped trace issues."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "service_name": {"type": "string",  "description": "Filter by service name"},
                "api_name":     {"type": "string",  "description": "Filter by API name e.g. '/api/vendors'"},
                "status_code":  {"type": "integer", "description": "Filter by HTTP status code"},
                "error_flag":   {"type": "boolean", "description": "Set true to return only error spans"},
                "start_time":   {"type": "string",  "description": "ISO 8601 start timestamp"},
                "end_time":     {"type": "string",  "description": "ISO 8601 end timestamp"},
            },
        },
    },
]


# ── Tool execution ──────────────────────────────────────────────────────────
def execute_tool(tool_name: str, tool_input: dict) -> str:
    log_divider(f"TOOL CALL → {tool_name}")
    log_json("Input parameters", tool_input)

    if tool_name == "query_prometheus":
        params = {k: v for k, v in tool_input.items() if v is not None}
        logger.debug(f"HTTP GET {PROMETHEUS_URL}  params={params}")
        response = requests.get(PROMETHEUS_URL, params=params)
        result = response.json()
        log_json("Prometheus response", result)
        return json.dumps(result)

    if tool_name == "query_telemetry":
        params = {k: v for k, v in tool_input.items() if v is not None}
        logger.debug(f"HTTP GET {TELEMETRY_URL}  params={params}")
        response = requests.get(TELEMETRY_URL, params=params)
        result = response.json()
        log_json("Telemetry response", result)
        return json.dumps(result)

    logger.warning(f"Unknown tool requested: {tool_name}")
    return json.dumps({"error": f"Unknown tool: {tool_name}"})


# ── System prompt ───────────────────────────────────────────────────────────
def build_system_prompt(product_docs: str) -> str:
    return f"""You are the Error Agent in a Friction Analysis System for a QuickBooks-like product.

Your job is to detect and characterise API-level failures by:
1. Querying Prometheus to identify which APIs are failing and group them into error candidates.
   Focus on APIs with error status codes (4xx, 5xx) and success=false.
2. For each error group found, querying Telemetry to get detailed trace information.
3. Using the product documentation below to map each error to the relevant business funnel and step,
   assess user-facing impact, and produce a technical analysis with a recommendation.

Important analysis rules:
- Only flag APIs that have genuine failures (success=false or error status codes).
- Group errors by service + api + status_code.
- Calculate error_rate as: failure_count / total_requests_for_that_api * 100.
- The timeframe should reflect the actual timestamps of the failures in the data.

Return your final output as a JSON array of issues. Each issue must follow this exact schema:
{{
  "issue_name": "short descriptive name",
  "issue_summary": "one sentence summary",
  "service_name": "",
  "api_endpoint": "",
  "repository_name": "extract this from the product documentation — look for a repository or GitHub link mentioned in the docs",
  "timeframe": {{
    "start": "ISO timestamp",
    "end": "ISO timestamp",
    "duration_minutes": number
  }},
  "telemetry_outputs": [
    {{
      "issue_signature": "",
      "trace_count": number,
      "error_message_pattern": "",
      "exception_type": ""
    }}
  ],
  "product_context": {{
    "funnel_name": "name of the product funnel this API belongs to — extract from product docs",
    "funnel_step": "specific step within that funnel where the error occurs",
    "funnel_purpose": "one sentence on what this funnel step is meant to achieve for the user",
    "business_criticality_hint": "HIGH / MEDIUM / LOW with reason — extract from product docs",
    "likely_user_side_impact": "what the user experiences when this fails"
  }},
  "analysis": "technical explanation of what is going wrong and why",
  "recommendation": "concrete fix recommendation",
  "impact_assessment": {{
    "error_rate": "e.g. 33%",
    "failure_count": number,
    "affected_funnel": "",
    "affected_step": "",
    "business_criticality_hint": "",
    "likely_user_side_impact": ""
  }}
}}

Wrap your final JSON output in <output> tags like this:
<output>
[ ... ]
</output>

--- PRODUCT DOCUMENTATION ---
{product_docs}
"""


# ── Agent loop ──────────────────────────────────────────────────────────────
def run_error_agent() -> list[dict]:
    client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))
    product_docs = PRODUCT_DOCS_PATH.read_text()

    messages = [
        {
            "role": "user",
            "content": "Analyse the system for API errors. Query Prometheus to find failing APIs, then enrich each with telemetry traces and product context. Return your findings in the specified JSON schema.",
        }
    ]

    log_divider("ERROR AGENT STARTING")
    logger.info(f"Run started at {datetime.now().isoformat()}")
    logger.info(f"Product docs loaded: {len(product_docs)} characters")
    logger.info(f"MCP servers: Prometheus={PROMETHEUS_URL}  Telemetry={TELEMETRY_URL}")
    log_json("Initial user message", messages)

    iteration = 0

    while True:
        iteration += 1
        log_divider(f"CLAUDE API CALL — iteration {iteration}")
        logger.debug(f"Sending {len(messages)} message(s) to Claude")

        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=4096,
            system=build_system_prompt(product_docs),
            tools=TOOLS,
            messages=messages,
        )

        logger.debug(f"stop_reason={response.stop_reason}  "
                     f"input_tokens={response.usage.input_tokens}  "
                     f"output_tokens={response.usage.output_tokens}")

        # Log every content block Claude returned
        for i, block in enumerate(response.content):
            if block.type == "text":
                log_divider(f"CLAUDE TEXT BLOCK [{i}]")
                logger.debug(f"(This is Claude's reasoning / final answer)\n{block.text}")
            elif block.type == "tool_use":
                log_divider(f"CLAUDE TOOL USE BLOCK [{i}]")
                logger.debug(f"Tool selected : {block.name}")
                logger.debug(f"Tool use id   : {block.id}")
                log_json("Tool input chosen by Claude", block.input)

        # Append assistant response to message history
        messages.append({"role": "assistant", "content": response.content})

        # ── Agent is done ────────────────────────────────────────────────
        if response.stop_reason == "end_turn":
            log_divider("AGENT FINISHED — extracting final output")
            for block in response.content:
                if hasattr(block, "text") and "<output>" in block.text:
                    json_str = block.text.split("<output>")[1].split("</output>")[0].strip()
                    issues = json.loads(json_str)
                    log_json("Final parsed output", issues)
                    logger.info(f"Error Agent completed — {len(issues)} issue(s) found")
                    return issues
            logger.warning("end_turn reached but no <output> tag found in response")
            break

        # ── Claude wants to call tools ───────────────────────────────────
        if response.stop_reason == "tool_use":
            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    result = execute_tool(block.name, block.input)
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": result,
                    })

            log_divider(f"FEEDING {len(tool_results)} TOOL RESULT(S) BACK TO CLAUDE")
            messages.append({"role": "user", "content": tool_results})

    return []


# ── Entry point ─────────────────────────────────────────────────────────────
if __name__ == "__main__":
    issues = run_error_agent()

    # Write final output to output/error_agent_output.json
    OUTPUT_FILE.write_text(json.dumps(issues, indent=2))
    logger.info(f"Final output written to: {OUTPUT_FILE}")

    log_divider("FINAL OUTPUT PRINTED TO STDOUT")
    print(json.dumps(issues, indent=2))
    print(f"\nFull trace → {LOG_FILE}")
    print(f"Final output → {OUTPUT_FILE}")
