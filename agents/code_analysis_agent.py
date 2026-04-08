"""
Code Analysis Agent
--------------------
Activated for High-priority issues only. Fetches source code from GitHub
via the GitHub REST API (used as MCP tools) and identifies the precise
root cause and fix at the code level.

Strategy:
  1. Fetch the Code Structure Document (code_structure_flow.md) from the repo
  2. Parse it to identify relevant file paths for the affected service + API
  3. Fetch those files directly from GitHub
  4. Analyse the code in-context and produce a precise fix recommendation
  Fallback: if the path cannot be resolved from the Code Structure Document,
            use GitHub code search before failing gracefully.

Input:  output/prioritization_output.json  (High priority groups only)
Output: output/code_analysis_output.json
"""

import json
import logging
import os
from base64 import b64decode
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import anthropic
import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")

# ── Paths ────────────────────────────────────────────────────────────────────
INPUT_FILE  = Path(__file__).parent.parent / "output" / "prioritization_output.json"
LOG_FILE    = Path(__file__).parent.parent / "output" / "logs" / "code_analysis_agent.log"
OUTPUT_FILE = Path(__file__).parent.parent / "output" / "code_analysis_output.json"
LOG_FILE.parent.mkdir(parents=True, exist_ok=True)

GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN")
GITHUB_API   = "https://api.github.com"

# ── Logging ──────────────────────────────────────────────────────────────────
logger = logging.getLogger("code_analysis_agent")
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


# ── GitHub helpers ────────────────────────────────────────────────────────────
def _github_headers() -> dict:
    return {
        "Authorization": f"token {GITHUB_TOKEN}",
        "Accept": "application/vnd.github.v3+json",
    }


def _fetch_file(repo: str, path: str) -> dict:
    url      = f"{GITHUB_API}/repos/{repo}/contents/{path}"
    response = requests.get(url, headers=_github_headers())
    if response.status_code == 200:
        data    = response.json()
        content = b64decode(data["content"]).decode("utf-8")
        return {"path": path, "content": content, "size": data.get("size")}
    return {"path": path, "error": f"HTTP {response.status_code} — {response.json().get('message')}"}


def _search_code(repo: str, query: str) -> dict:
    url    = f"{GITHUB_API}/search/code"
    params = {"q": f"{query} repo:{repo}"}
    response = requests.get(url, headers=_github_headers(), params=params)
    if response.status_code == 200:
        items = response.json().get("items", [])
        return {
            "total_count": response.json().get("total_count"),
            "results": [{"path": i["path"], "url": i["html_url"]} for i in items[:5]],
        }
    return {"error": f"HTTP {response.status_code} — {response.json().get('message')}"}


# ── Tool definitions ──────────────────────────────────────────────────────────
TOOLS = [
    {
        "name": "get_code_structure_document",
        "description": (
            "Fetches the Code Structure Document (code_structure_flow.md) from the repository. "
            "This document maps every service, API endpoint, and folder path in the codebase. "
            "Always call this first to navigate to the right files."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "repo": {"type": "string", "description": "Repository in owner/name format"},
            },
            "required": ["repo"],
        },
    },
    {
        "name": "get_file_contents",
        "description": (
            "Fetches the full contents of a specific file from the GitHub repository. "
            "Use the path resolved from the Code Structure Document."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "repo": {"type": "string", "description": "Repository in owner/name format"},
                "path": {"type": "string", "description": "File path relative to repo root"},
            },
            "required": ["repo", "path"],
        },
    },
    {
        "name": "search_code",
        "description": (
            "Fallback: search the repository for code matching a query using GitHub code search. "
            "Use this only if the Code Structure Document does not resolve the file path."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "repo":  {"type": "string", "description": "Repository in owner/name format"},
                "query": {"type": "string", "description": "Search query e.g. 'CreateVendorBody email'"},
            },
            "required": ["repo", "query"],
        },
    },
]


# ── Tool execution ────────────────────────────────────────────────────────────
def execute_tool(name: str, input_data: dict) -> str:
    repo = input_data.get("repo", "")

    log_divider(f"TOOL CALL → {name}")
    log_json("Input", input_data)

    if name == "get_code_structure_document":
        result = _fetch_file(repo, "code_structure_flow.md")

    elif name == "get_file_contents":
        result = _fetch_file(repo, input_data.get("path", ""))

    elif name == "search_code":
        result = _search_code(repo, input_data.get("query", ""))

    else:
        result = {"error": f"Unknown tool: {name}"}

    # Log a preview (full file contents can be large)
    preview = json.dumps(result)
    logger.debug(f"Result preview (first 300 chars): {preview[:300]}...")
    return json.dumps(result)


# ── System prompt ─────────────────────────────────────────────────────────────
def build_system_prompt(issue_context: dict) -> str:
    return f"""You are the Code Analysis Agent in a Friction Analysis System.

You have been activated because the following issue was classified as HIGH priority:

Issue: {issue_context.get('issue_name')}
Summary: {issue_context.get('issue_summary')}
Service: {issue_context.get('service_name')}
API Endpoint: {issue_context.get('api_endpoint')}
Repository: {issue_context.get('repository_name')}
Analysis: {issue_context.get('analysis')}
Telemetry: {json.dumps(issue_context.get('telemetry_outputs', []), indent=2)}

Your task:
1. Fetch the Code Structure Document to understand the repo layout and identify relevant files.
2. Fetch the specific files for the affected service and API endpoint — focus on:
   - The backend route handler
   - The Zod validation schema
   - The frontend form component
   - The OpenAPI spec if relevant
3. Analyse the code to pinpoint the exact root cause at the line level.
4. Produce a precise, actionable fix recommendation referencing specific files, functions, and line-level changes.

Return your final output as JSON with this exact schema:
{{
  "repo_name": "",
  "files_analysed": ["list of file paths you fetched"],
  "root_cause_location": {{
    "file": "exact file path",
    "description": "what is wrong at the code level"
  }},
  "fix_recommendation": "precise fix — reference specific files, functions, field names, and the exact change needed"
}}

Wrap in <output> tags:
<output>
{{ ... }}
</output>
"""


# ── Agent loop ─────────────────────────────────────────────────────────────────
def run_code_analysis_for_issue(client: anthropic.Anthropic, issue: dict) -> dict:
    messages = [
        {
            "role": "user",
            "content": "Fetch the code structure document, identify the relevant files, analyse the code, and produce a precise fix recommendation.",
        }
    ]

    log_divider(f"CODE ANALYSIS — {issue.get('issue_name')}")
    iteration = 0

    while True:
        iteration += 1
        log_divider(f"CLAUDE API CALL — iteration {iteration}")

        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=8096,
            system=build_system_prompt(issue),
            tools=TOOLS,
            messages=messages,
        )

        logger.debug(
            f"stop_reason={response.stop_reason}  "
            f"input_tokens={response.usage.input_tokens}  "
            f"output_tokens={response.usage.output_tokens}"
        )

        for i, block in enumerate(response.content):
            if block.type == "text":
                log_divider(f"CLAUDE TEXT BLOCK [{i}]")
                logger.debug(block.text)
            elif block.type == "tool_use":
                log_divider(f"CLAUDE TOOL USE BLOCK [{i}]")
                logger.debug(f"Tool: {block.name}  id: {block.id}")
                log_json("Tool input", block.input)

        messages.append({"role": "assistant", "content": response.content})

        if response.stop_reason == "end_turn":
            log_divider("AGENT DONE — extracting output")
            for block in response.content:
                if hasattr(block, "text") and "<output>" in block.text:
                    json_str = block.text.split("<output>")[1].split("</output>")[0].strip()
                    result   = json.loads(json_str)
                    log_json("Code Analysis result", result)
                    return result
            logger.warning("end_turn but no <output> tag found")
            return {}

        if response.stop_reason == "tool_use":
            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    result = execute_tool(block.name, block.input)
                    tool_results.append({
                        "type":        "tool_result",
                        "tool_use_id": block.id,
                        "content":     result,
                    })
            log_divider(f"FEEDING {len(tool_results)} TOOL RESULT(S) BACK TO CLAUDE")
            messages.append({"role": "user", "content": tool_results})


# ── Main runner ───────────────────────────────────────────────────────────────
def run_code_analysis_agent() -> list[dict]:
    client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))
    groups = json.loads(INPUT_FILE.read_text())

    log_divider("CODE ANALYSIS AGENT STARTING")
    logger.info(f"Run started at {datetime.now().isoformat()}")

    # Only process High priority groups that require code analysis
    high_priority = [g for g in groups if g.get("routing", {}).get("requires_code_analysis")]
    logger.info(f"{len(high_priority)}/{len(groups)} group(s) require code analysis")

    results = []

    for group in high_priority:
        # Pull issue context from the error_issues in the group
        error_issue  = group.get("error_issues", [{}])[0]
        issue_context = {
            "issue_name":       error_issue.get("issue_name"),
            "issue_summary":    error_issue.get("issue_summary"),
            "service_name":     error_issue.get("service_name"),
            "api_endpoint":     error_issue.get("api_endpoint"),
            "repository_name":  error_issue.get("repository_name"),
            "analysis":         error_issue.get("analysis"),
            "telemetry_outputs": error_issue.get("telemetry_outputs", []),
        }

        log_json("Issue context passed to agent", issue_context)
        code_analysis = run_code_analysis_for_issue(client, issue_context)

        # Attach the code analysis result to the group
        group["summary"]["code_analysis"] = code_analysis
        results.append(group)

    logger.info(f"Code Analysis Agent completed — {len(results)} group(s) analysed")
    return results


# ── Entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    results = run_code_analysis_agent()

    OUTPUT_FILE.write_text(json.dumps(results, indent=2))
    logger.info(f"Output written to: {OUTPUT_FILE}")

    print("\n── Code Analysis Output ──────────────────────────────────────────")
    for g in results:
        ca = g.get("summary", {}).get("code_analysis", {})
        print(f"  Repo         : {ca.get('repo_name')}")
        print(f"  Files read   : {ca.get('files_analysed')}")
        print(f"  Root cause   : {ca.get('root_cause_location')}")
        print(f"  Fix          : {ca.get('fix_recommendation', '')[:200]}...")
    print(f"\nFull trace → {LOG_FILE}")
    print(f"Output     → {OUTPUT_FILE}")
