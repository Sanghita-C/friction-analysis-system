"""
Trace Server — Friction Analysis Pipeline Visualizer
------------------------------------------------------
Serves an interactive pipeline trace UI at http://localhost:8004

GET /                    → HTML trace board
GET /api/pipeline        → Node summary for all pipeline stages
GET /api/trace/{node_id} → Step-by-step trace for a specific node
"""

import json
import re
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse

app = FastAPI(title="Friction Analysis Trace")

BASE        = Path(__file__).parent.parent
OUTPUT_DIR  = BASE / "output"
LOGS_DIR    = OUTPUT_DIR / "logs"

TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3}\s+\w+\s+")

def _c(line: str) -> str:
    """Strip log timestamp prefix."""
    return TIMESTAMP_RE.sub("", line).strip()


# ── Pipeline node definitions ────────────────────────────────────────────────
NODES = [
    {"id": "error_agent",           "label": "Error Agent",            "type": "llm_tool",    "stage": 1, "branch": "A",
     "desc": "Queries Prometheus + Telemetry MCPs to find failing APIs and enrich with trace data",
     "log": "error_agent.log",      "out": "error_agent_output.json"},

    {"id": "clickstream",           "label": "Clickstream Pipeline",   "type": "engine",      "stage": 1, "branch": "B",
     "desc": "Reconstructs user sessions, applies friction detection rules, groups by issue identity",
     "out": "clickstream_friction_groups.json"},

    {"id": "user_interaction",      "label": "UI Agent",               "type": "llm_single",  "stage": 1, "branch": "B",
     "desc": "Analyses clickstream friction groups purely from user behaviour perspective",
     "log": "user_interaction_agent.log", "out": "user_interaction_output.json"},

    {"id": "correlation",           "label": "Correlation Engine",     "type": "engine",      "stage": 2,
     "desc": "Joins backend + UI signals by funnel::step, sets diagnostic flags",
     "out": "correlation_output.json"},

    {"id": "correlation_summarizer","label": "Correlation Summarizer", "type": "llm_single",  "stage": 3,
     "desc": "Synthesises combined signals into a unified summary with 5-dimension scores",
     "log": "correlation_summarizer_agent.log", "out": "correlation_summarizer_output.json"},

    {"id": "prioritization",        "label": "Prioritization Layer",   "type": "engine",      "stage": 4,
     "desc": "Weighted average of 5 scores → High / Medium / Low priority tags",
     "out": "prioritization_output.json"},

    {"id": "code_analysis",         "label": "Code Analysis Agent",    "type": "llm_tool",    "stage": 5,
     "desc": "Fetches GitHub source files to pinpoint root cause at file + line level",
     "log": "code_analysis_agent.log", "out": "code_analysis_output.json"},

    {"id": "recommendation",        "label": "Recommendation Layer",   "type": "llm_single",  "stage": 6,
     "desc": "Routes issues to teams and generates actionable Jira-style tickets",
     "log": "recommendation_layer.log", "out": "recommendation_output.json"},
]

NODE_MAP = {n["id"]: n for n in NODES}


# ── Log parsers ───────────────────────────────────────────────────────────────
def _parse_llm_log(log_path: Path) -> dict:
    """Parse any LLM agent log (tool-loop or single-call) into trace steps."""
    steps = []
    stats = {"iterations": 0, "total_in": 0, "total_out": 0, "tool_names": []}

    if not log_path.exists():
        return {"steps": steps, "stats": stats}

    lines = [_c(l) for l in log_path.read_text(encoding="utf-8").splitlines()]
    current_iter   = 0
    in_text_block  = False
    in_tool_input  = False
    text_lines     = []
    tool_inp_lines = []
    last_llm_step  = None
    last_tool_step = None

    for line in lines:
        # ── Start ──────────────────────────────────────────────
        if "Run started at" in line:
            ts = line.split("Run started at")[-1].strip()
            steps.append({"type": "start", "label": "Agent started", "detail": ts})

        # ── Context info ───────────────────────────────────────
        elif any(x in line for x in [
            "Product docs loaded", "MCP servers:", "Friction groups loaded",
            "Correlated groups loaded", "Groups to process", "group(s) require code analysis",
        ]) and line and "─" not in line:
            steps.append({"type": "info", "label": "Context loaded", "detail": line[:180]})

        # ── Claude API call ────────────────────────────────────
        elif "CLAUDE API CALL" in line and "─" not in line:
            current_iter += 1
            stats["iterations"] = current_iter
            label = line.split("CLAUDE API CALL")[-1].strip(" —").strip() or f"iteration {current_iter}"
            in_text_block = False
            in_tool_input = False

        elif "stop_reason=" in line:
            m = re.search(r"stop_reason=(\S+)\s+input_tokens=(\d+)\s+output_tokens=(\d+)", line)
            if m:
                stop, tin, tout = m.group(1), int(m.group(2)), int(m.group(3))
                stats["total_in"]  += tin
                stats["total_out"] += tout
                step = {
                    "type": "llm_call",
                    "label": f"Claude · iteration {current_iter}",
                    "detail": f"stop={stop} · {tin:,} in / {tout:,} out tokens",
                    "stop": stop,
                    "thought": "",
                }
                steps.append(step)
                last_llm_step = step

        # ── Claude reasoning text ──────────────────────────────
        elif "CLAUDE TEXT BLOCK" in line:
            in_text_block = True
            text_lines    = []
            in_tool_input = False

        elif in_text_block:
            if "─" * 10 in line or "CLAUDE TOOL USE" in line or "CLAUDE API CALL" in line:
                in_text_block = False
                thought = " ".join(text_lines)[:280]
                if thought and last_llm_step:
                    last_llm_step["thought"] = thought
            elif line and line != "(This is Claude's reasoning / final answer)":
                text_lines.append(line)

        # ── Tool selected (error_agent format) ────────────────
        elif line.startswith("Tool selected :"):
            tool_name = line.split("Tool selected :")[-1].strip()
            t = {"type": "tool_call", "label": f"Tool: {tool_name}", "detail": ""}
            steps.append(t)
            last_tool_step = t
            if tool_name not in stats["tool_names"]:
                stats["tool_names"].append(tool_name)
            in_tool_input  = False

        # ── Tool selected (code_analysis format) ──────────────
        elif line.startswith("Tool:") and "id:" in line:
            tool_name = line.split("Tool:")[1].split("id:")[0].strip()
            t = {"type": "tool_call", "label": f"Tool: {tool_name}", "detail": ""}
            steps.append(t)
            last_tool_step = t
            if tool_name not in stats["tool_names"]:
                stats["tool_names"].append(tool_name)

        # ── Tool input ─────────────────────────────────────────
        elif "Tool input chosen by Claude:" in line or \
             ("Tool input:" in line and "chosen" not in line):
            in_tool_input  = True
            tool_inp_lines = []
            in_text_block  = False

        elif in_tool_input:
            if "─" * 10 in line or not line:
                if tool_inp_lines and last_tool_step:
                    try:
                        inp = json.loads("\n".join(tool_inp_lines))
                        last_tool_step["detail"] = " · ".join(
                            f"{k}={str(v)[:40]}" for k, v in list(inp.items())[:3]
                        )
                    except Exception:
                        last_tool_step["detail"] = " ".join(tool_inp_lines)[:100]
                in_tool_input = False
            elif line:
                tool_inp_lines.append(line)

        # ── Tool result ────────────────────────────────────────
        elif "Result preview" in line:
            preview = line.split("Result preview (first 300 chars):")[-1].strip()[:140]
            steps.append({"type": "tool_result", "label": "Tool result", "detail": preview})

        # ── Routing info (recommendation layer) ───────────────
        elif "→ teams=" in line and "priority=" in line:
            steps.append({"type": "info", "label": "Routing decision", "detail": line[:180]})

        # ── Completion ─────────────────────────────────────────
        elif any(x in line for x in ["AGENT DONE", "completed —", "Layer completed"]) and "─" not in line:
            steps.append({"type": "done", "label": "Completed", "detail": line[:180]})

    return {"steps": steps, "stats": stats}


def _parse_engine(node: dict) -> dict:
    """Build synthetic trace steps for pure-Python engine stages from output files."""
    steps = []
    out_path = OUTPUT_DIR / node["out"]

    steps.append({"type": "start", "label": "Engine started", "detail": node["desc"]})

    if not out_path.exists():
        steps.append({"type": "info", "label": "No output found", "detail": str(out_path)})
        return {"steps": steps, "stats": {}}

    try:
        data = json.loads(out_path.read_text(encoding="utf-8"))
    except Exception as e:
        steps.append({"type": "info", "label": "Parse error", "detail": str(e)})
        return {"steps": steps, "stats": {}}

    nid = node["id"]

    if nid == "clickstream":
        total_sessions = sum(len(g.get("session_ids", [])) for g in data)
        steps.append({"type": "info",   "label": "Sessions processed",    "detail": f"{total_sessions} session(s) scanned"})
        steps.append({"type": "info",   "label": "Friction rules applied", "detail": "Rule 1: attempt_number > 3 · Rule 2: error event names (temporary)"})
        for g in data:
            steps.append({"type": "tool_result", "label": f"Group: {g.get('primary_event', '?')}",
                          "detail": f"{g.get('session_count', 0)} session(s) · {g.get('page_url', '')}"})
        steps.append({"type": "output", "label": f"Output — {len(data)} friction group(s)", "detail": ""})

    elif nid == "correlation":
        for g in data:
            key = f"{g.get('funnel_name')}::{g.get('funnel_step')}"
            ne  = len(g.get("error_issues", []))
            nu  = len(g.get("ui_issues", []))
            steps.append({"type": "tool_result", "label": f"Matched: {key}",
                          "detail": f"{ne} backend issue(s) + {nu} UI issue(s)"})
        steps.append({"type": "output", "label": f"Output — {len(data)} correlated group(s)", "detail": ""})

    elif nid == "prioritization":
        counts = {"High": 0, "Medium": 0, "Low": 0}
        for g in data:
            tag = g.get("summary", {}).get("priority_tag", "?")
            counts[tag] = counts.get(tag, 0) + 1
            ws = g.get("summary", {}).get("weighted_score", "?")
            steps.append({"type": "tool_result",
                          "label": f"{g['funnel_name']}::{g['funnel_step']}",
                          "detail": f"weighted_score={ws} → {tag}"})
        steps.append({"type": "output",
                      "label": f"Output — High={counts['High']} Medium={counts['Medium']} Low={counts['Low']}",
                      "detail": ""})

    return {"steps": steps, "stats": {"output_count": len(data) if isinstance(data, list) else 1}}


def _attach_output(steps: list, node: dict):
    """Append a final output step from the output JSON file."""
    out_path = OUTPUT_DIR / node["out"]
    if not out_path.exists():
        return
    try:
        data = json.loads(out_path.read_text(encoding="utf-8"))
        count = len(data) if isinstance(data, list) else 1
        detail = ""
        if isinstance(data, list) and data:
            first = data[0]
            detail = (first.get("issue_name") or
                      first.get("issue_summary", "")[:100] or
                      first.get("overall_issue_summary", "")[:100] or
                      first.get("ticket_id", ""))
        steps.append({"type": "output", "label": f"Output — {count} item(s)", "detail": detail})
    except Exception:
        pass


# ── API endpoints ─────────────────────────────────────────────────────────────
@app.get("/api/pipeline")
def pipeline_summary():
    summary = []
    for node in NODES:
        log_exists = bool(node.get("log") and (LOGS_DIR / node["log"]).exists())
        out_exists = (OUTPUT_DIR / node["out"]).exists()
        summary.append({
            "id":        node["id"],
            "label":     node["label"],
            "type":      node["type"],
            "stage":     node["stage"],
            "branch":    node.get("branch"),
            "desc":      node["desc"],
            "has_log":   log_exists,
            "has_output": out_exists,
        })
    return JSONResponse(content=summary)


@app.get("/api/trace/{node_id}")
def node_trace(node_id: str):
    node = NODE_MAP.get(node_id)
    if not node:
        raise HTTPException(404, f"Unknown node: {node_id}")

    if node["type"] == "engine":
        result = _parse_engine(node)
    else:
        log_path = LOGS_DIR / node["log"]
        result   = _parse_llm_log(log_path)
        _attach_output(result["steps"], node)

    return JSONResponse(content={
        "id":    node["id"],
        "label": node["label"],
        "type":  node["type"],
        "desc":  node["desc"],
        **result,
    })


# ── HTML ──────────────────────────────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
def index():
    return HTMLResponse(HTML)


HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<title>Friction Pipeline Trace</title>
<style>
:root{
  --bg:#0d1117; --panel:#161b22; --border:#30363d;
  --blue:#58a6ff; --green:#3fb950; --orange:#e3b341;
  --purple:#bc8cff; --red:#f85149; --gray:#8b949e;
  --text:#e6edf3; --subtext:#8b949e;
  --llm:#1f6feb; --tool:#9a3412; --result:#166534; --engine:#4c1d95;
  --start:#1e3a5f; --output:#0d3321;
}
*{box-sizing:border-box;margin:0;padding:0;}
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",monospace;background:var(--bg);color:var(--text);height:100vh;display:flex;flex-direction:column;overflow:hidden;}

/* top bar */
.topbar{background:#161b22;border-bottom:1px solid var(--border);height:46px;display:flex;align-items:center;padding:0 16px;gap:12px;flex-shrink:0;}
.topbar .logo{font-size:14px;font-weight:700;color:var(--blue);letter-spacing:-0.3px;display:flex;align-items:center;gap:8px;}
.topbar .sep{color:var(--border);font-size:20px;}
.topbar .title{font-size:13px;color:var(--text);}
.topbar .spacer{flex:1;}
.tag{font-size:10px;font-weight:700;padding:2px 7px;border-radius:3px;background:#1f6feb22;color:var(--blue);border:1px solid #1f6feb55;}

/* main layout */
.main{display:flex;flex:1;overflow:hidden;}

/* pipeline panel */
.pipeline{width:320px;border-right:1px solid var(--border);overflow-y:auto;padding:16px 12px;display:flex;flex-direction:column;gap:8px;flex-shrink:0;background:var(--panel);}
.pipeline::-webkit-scrollbar{width:4px;} .pipeline::-webkit-scrollbar-thumb{background:#30363d;border-radius:2px;}

.stage-label{font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:1px;color:var(--subtext);padding:4px 6px;margin-top:4px;}

.parallel-row{display:flex;gap:6px;}
.parallel-row .node-btn{flex:1;}

.node-btn{
  background:#1c2128;border:1px solid var(--border);border-radius:6px;
  padding:10px 12px;cursor:pointer;text-align:left;transition:all .15s;
  display:flex;flex-direction:column;gap:4px;position:relative;
}
.node-btn:hover{border-color:#58a6ff55;background:#1f2937;}
.node-btn.active{border-color:var(--blue);background:#1f2937;}
.node-btn .n-label{font-size:12px;font-weight:600;color:var(--text);}
.node-btn .n-type{font-size:10px;font-weight:600;border-radius:3px;padding:1px 6px;display:inline-block;}
.type-llm_tool   .n-type{background:#1f6feb22;color:var(--blue);}
.type-llm_single .n-type{background:#1f6feb11;color:#79c0ff;}
.type-engine     .n-type{background:#6e40c911;color:var(--purple);}
.node-btn .n-status{position:absolute;top:8px;right:8px;font-size:11px;}
.status-ok   {color:var(--green);}
.status-none {color:var(--subtext);}

.arrow-down{text-align:center;color:var(--border);font-size:18px;line-height:1;padding:2px 0;}
.merge-arrow{text-align:center;color:var(--border);font-size:11px;color:var(--subtext);padding:2px 0;}

/* trace panel */
.trace-panel{flex:1;overflow:hidden;display:flex;flex-direction:column;}
.trace-header{padding:16px 20px 12px;border-bottom:1px solid var(--border);flex-shrink:0;}
.trace-header h2{font-size:16px;font-weight:700;color:var(--text);margin-bottom:4px;}
.trace-header .h-desc{font-size:12px;color:var(--subtext);}
.trace-header .stats-row{display:flex;gap:16px;margin-top:10px;}
.stat{display:flex;flex-direction:column;gap:2px;}
.stat-val{font-size:16px;font-weight:700;color:var(--blue);font-family:monospace;}
.stat-lbl{font-size:10px;color:var(--subtext);text-transform:uppercase;letter-spacing:0.5px;}

.trace-body{flex:1;overflow-y:auto;padding:20px;}
.trace-body::-webkit-scrollbar{width:5px;} .trace-body::-webkit-scrollbar-thumb{background:#30363d;border-radius:2px;}

.empty-state{color:var(--subtext);font-size:13px;text-align:center;padding:60px 20px;}

/* trace steps */
.trace-chain{display:flex;flex-direction:column;position:relative;}

.step-row{display:flex;gap:0;align-items:stretch;min-height:48px;}

.step-connector{width:32px;flex-shrink:0;display:flex;flex-direction:column;align-items:center;}
.step-dot{width:12px;height:12px;border-radius:50%;flex-shrink:0;margin-top:18px;}
.step-line{width:2px;flex:1;background:var(--border);margin-top:2px;}
.step-row:last-child .step-line{display:none;}

.step-card{flex:1;margin:8px 0;border-radius:6px;padding:10px 14px;border:1px solid;}

/* type colours */
.step-start   .step-dot{background:#4c9aff;} .step-start   .step-card{background:#1e3a5f22;border-color:#1e3a5f;}
.step-llm_call .step-dot{background:var(--blue);} .step-llm_call .step-card{background:#1f6feb15;border-color:#1f6feb44;}
.step-tool_call .step-dot{background:var(--orange);} .step-tool_call .step-card{background:#92400e15;border-color:#92400e44;}
.step-tool_result .step-dot{background:var(--green);} .step-tool_result .step-card{background:#16653415;border-color:#16653444;}
.step-info    .step-dot{background:var(--subtext);} .step-info    .step-card{background:#21262d;border-color:var(--border);}
.step-done    .step-dot{background:var(--green);} .step-done    .step-card{background:#16653415;border-color:#16653444;}
.step-output  .step-dot{background:var(--green);box-shadow:0 0 8px var(--green);} .step-output  .step-card{background:#0d332115;border-color:#3fb95066;}

.step-label{font-size:12px;font-weight:600;color:var(--text);}
.step-detail{font-size:11px;color:var(--subtext);margin-top:4px;line-height:1.5;font-family:monospace;word-break:break-all;}
.step-thought{font-size:11px;color:#adbac7;margin-top:6px;font-style:italic;line-height:1.5;padding:6px 8px;background:#0d1117;border-radius:4px;border-left:2px solid #1f6feb55;}
</style>
</head>
<body>

<div class="topbar">
  <div class="logo">⬡ Friction Analysis System</div>
  <span class="sep">/</span>
  <span class="title">Pipeline Trace</span>
  <div class="spacer"></div>
  <span class="tag">TRACE VIEWER</span>
</div>

<div class="main">

  <!-- Pipeline graph -->
  <div class="pipeline" id="pipeline"></div>

  <!-- Trace detail -->
  <div class="trace-panel">
    <div class="trace-header" id="trace-header">
      <h2>Select a node</h2>
      <div class="h-desc">Click any stage on the left to view its execution trace</div>
    </div>
    <div class="trace-body" id="trace-body">
      <div class="empty-state">← Click a pipeline stage to inspect its trace</div>
    </div>
  </div>

</div>

<script>
let pipelineNodes = [];
let activeId = null;

const TYPE_LABELS = {
  llm_tool:   'LLM · Tool loop',
  llm_single: 'LLM · Single call',
  engine:     'Pure Python engine',
};

const TYPE_SHORT = {
  llm_tool:   'LLM Tool Loop',
  llm_single: 'LLM Agent',
  engine:     'Engine',
};

// ── Build pipeline graph ───────────────────────────────────────────────────
function buildPipeline(nodes) {
  const el = document.getElementById('pipeline');
  el.innerHTML = '';

  // Stage 1 parallel
  const s1nodes = nodes.filter(n => n.stage === 1);
  const branchA = s1nodes.filter(n => n.branch === 'A');
  const branchB = s1nodes.filter(n => n.branch === 'B');

  const stageLabel = document.createElement('div');
  stageLabel.className = 'stage-label';
  stageLabel.textContent = 'Stage 1 — Parallel branches';
  el.appendChild(stageLabel);

  const row = document.createElement('div');
  row.className = 'parallel-row';

  // Branch A (Error Agent)
  const colA = document.createElement('div');
  colA.style.cssText = 'flex:1;display:flex;flex-direction:column;gap:6px;';
  branchA.forEach(n => colA.appendChild(makeNodeBtn(n)));
  row.appendChild(colA);

  // Branch B (Clickstream → UI Agent stacked)
  const colB = document.createElement('div');
  colB.style.cssText = 'flex:1;display:flex;flex-direction:column;gap:4px;';
  branchB.forEach((n, i) => {
    if (i > 0) {
      const arr = document.createElement('div');
      arr.style.cssText = 'text-align:center;color:#30363d;font-size:12px;';
      arr.textContent = '↓';
      colB.appendChild(arr);
    }
    colB.appendChild(makeNodeBtn(n));
  });
  row.appendChild(colB);
  el.appendChild(row);

  // Merge arrow
  const merge = document.createElement('div');
  merge.className = 'merge-arrow';
  merge.textContent = '↘  join  ↙';
  el.appendChild(merge);

  // Stages 2–6
  const sequential = nodes.filter(n => n.stage > 1);
  let lastStage = 1;
  sequential.forEach(n => {
    if (n.stage !== lastStage) {
      if (lastStage > 1) {
        const arr = document.createElement('div');
        arr.className = 'arrow-down';
        arr.textContent = '↓';
        el.appendChild(arr);
      }
      const sl = document.createElement('div');
      sl.className = 'stage-label';
      sl.textContent = `Stage ${n.stage}`;
      el.appendChild(sl);
      lastStage = n.stage;
    }
    el.appendChild(makeNodeBtn(n));
  });
}

function makeNodeBtn(node) {
  const btn = document.createElement('button');
  btn.className = `node-btn type-${node.type}`;
  btn.dataset.id = node.id;

  const statusIcon = node.has_output ? '<span class="n-status status-ok">✓</span>' : '<span class="n-status status-none">○</span>';
  btn.innerHTML = `
    ${statusIcon}
    <span class="n-label">${node.label}</span>
    <span class="n-type">${TYPE_SHORT[node.type]}</span>`;

  btn.addEventListener('click', () => loadTrace(node.id));
  return btn;
}

// ── Load trace for a node ──────────────────────────────────────────────────
async function loadTrace(nodeId) {
  // Update active state
  document.querySelectorAll('.node-btn').forEach(b => {
    b.classList.toggle('active', b.dataset.id === nodeId);
  });
  activeId = nodeId;

  const node = pipelineNodes.find(n => n.id === nodeId);
  const header = document.getElementById('trace-header');
  const body   = document.getElementById('trace-body');

  header.innerHTML = `<h2>${node.label}</h2><div class="h-desc">${node.desc}</div>`;
  body.innerHTML   = '<div class="empty-state">Loading trace…</div>';

  const res  = await fetch(`/api/trace/${nodeId}`);
  const data = await res.json();

  // Stats
  const stats = data.stats || {};
  const statsHTML = buildStats(node.type, stats);
  if (statsHTML) {
    header.innerHTML += `<div class="stats-row">${statsHTML}</div>`;
  }

  // Steps
  body.innerHTML = '';
  const chain = document.createElement('div');
  chain.className = 'trace-chain';

  (data.steps || []).forEach(step => {
    chain.appendChild(makeStepRow(step));
  });

  if (!data.steps || data.steps.length === 0) {
    body.innerHTML = '<div class="empty-state">No trace data — run the pipeline first</div>';
  } else {
    body.appendChild(chain);
  }
}

function buildStats(type, stats) {
  if (type === 'engine') {
    const count = stats.output_count ?? '—';
    return stat(count, 'output items');
  }
  const iters  = stats.iterations   ?? 0;
  const tokIn  = stats.total_in     ?? 0;
  const tokOut = stats.total_out    ?? 0;
  const tools  = (stats.tool_names  ?? []).join(', ') || '—';
  let html = '';
  if (iters)  html += stat(iters, 'iterations');
  if (tokIn)  html += stat(fmtNum(tokIn),  'tokens in');
  if (tokOut) html += stat(fmtNum(tokOut), 'tokens out');
  if (stats.tool_names && stats.tool_names.length) html += stat(stats.tool_names.length, 'tool types');
  return html;
}

function stat(val, lbl) {
  return `<div class="stat"><span class="stat-val">${val}</span><span class="stat-lbl">${lbl}</span></div>`;
}

function fmtNum(n) {
  return Number(n).toLocaleString();
}

function makeStepRow(step) {
  const row = document.createElement('div');
  row.className = `step-row step-${step.type}`;

  const connector = document.createElement('div');
  connector.className = 'step-connector';
  connector.innerHTML = '<div class="step-dot"></div><div class="step-line"></div>';

  const card = document.createElement('div');
  card.className = 'step-card';

  let html = `<div class="step-label">${escHtml(step.label)}</div>`;
  if (step.detail) html += `<div class="step-detail">${escHtml(step.detail)}</div>`;
  if (step.thought) html += `<div class="step-thought">"${escHtml(step.thought)}"</div>`;
  card.innerHTML = html;

  row.appendChild(connector);
  row.appendChild(card);
  return row;
}

function escHtml(s) {
  return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}

// ── Init ───────────────────────────────────────────────────────────────────
fetch('/api/pipeline')
  .then(r => r.json())
  .then(nodes => {
    pipelineNodes = nodes;
    buildPipeline(nodes);
  });
</script>
</body>
</html>"""
