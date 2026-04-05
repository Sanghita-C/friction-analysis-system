import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, Query

app = FastAPI(title="Telemetry MCP Server")

DATA_FILE = Path(__file__).parent.parent / "data" / "telemetry.log"


def load_spans():
    """Load only span entries from the telemetry log (lines that have a trace_id)."""
    spans = []
    with open(DATA_FILE) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            entry = json.loads(line)
            if "trace_id" not in entry:
                continue
            spans.append(entry)
    return spans


@app.get("/traces")
def get_traces(
    service_name: str = Query(None),
    api_name: str = Query(None),
    status_code: int = Query(None),
    error_flag: bool = Query(None),
    start_time: str = Query(None),
    end_time: str = Query(None),
):
    spans = load_spans()

    if service_name:
        spans = [s for s in spans if s.get("service_name") == service_name]
    if api_name:
        spans = [s for s in spans if s.get("api_name") == api_name]
    if status_code is not None:
        spans = [s for s in spans if s.get("status_code") == status_code]
    if error_flag is not None:
        spans = [s for s in spans if s.get("error_flag") == error_flag]
    if start_time:
        start_dt = datetime.fromisoformat(start_time.replace("Z", "+00:00"))
        spans = [s for s in spans if datetime.fromisoformat(s["timestamp"].replace("Z", "+00:00")) >= start_dt]
    if end_time:
        end_dt = datetime.fromisoformat(end_time.replace("Z", "+00:00"))
        spans = [s for s in spans if datetime.fromisoformat(s["timestamp"].replace("Z", "+00:00")) <= end_dt]

    # Group by stacktrace_fingerprint (fall back to error_message if no fingerprint)
    groups = defaultdict(list)
    for span in spans:
        key = span.get("stacktrace_fingerprint") or span.get("error_message") or "unknown"
        groups[key].append(span)

    grouped_trace_issues = []
    for signature, group_spans in groups.items():
        sample = group_spans[0]
        grouped_trace_issues.append({
            "issue_signature": signature,
            "trace_count": len(group_spans),
            "error_message_pattern": sample.get("error_message"),
            "exception_type": sample.get("exception_type"),
            "status_code": sample.get("status_code"),
            "service_name": sample.get("service_name"),
            "api_name": sample.get("api_name"),
            "span_status": sample.get("span_status"),
            "sample_trace_ids": [s["trace_id"] for s in group_spans[:3]],
        })

    return {
        "total_spans_matched": len(spans),
        "grouped_trace_issues": grouped_trace_issues,
    }


@app.get("/health")
def health():
    return {"status": "ok"}
