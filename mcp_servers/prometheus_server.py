import json
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, Query

app = FastAPI(title="Prometheus MCP Server")

DATA_FILE = Path(__file__).parent.parent / "data" / "prometheus.log"


def load_logs():
    logs = []
    with open(DATA_FILE) as f:
        for line in f:
            line = line.strip()
            if line:
                logs.append(json.loads(line))
    return logs


@app.get("/logs")
def get_logs(
    service: str = Query(None),
    api: str = Query(None),
    status_code: int = Query(None),
    success: bool = Query(None),
    start_time: str = Query(None),
    end_time: str = Query(None),
):
    logs = load_logs()

    if service:
        logs = [l for l in logs if l.get("service") == service]
    if api:
        logs = [l for l in logs if l.get("api") == api]
    if status_code is not None:
        logs = [l for l in logs if l.get("status_code") == status_code]
    if success is not None:
        logs = [l for l in logs if l.get("success") == success]
    if start_time:
        start_dt = datetime.fromisoformat(start_time.replace("Z", "+00:00"))
        logs = [l for l in logs if datetime.fromisoformat(l["timestamp"].replace("Z", "+00:00")) >= start_dt]
    if end_time:
        end_dt = datetime.fromisoformat(end_time.replace("Z", "+00:00"))
        logs = [l for l in logs if datetime.fromisoformat(l["timestamp"].replace("Z", "+00:00")) <= end_dt]

    return {"count": len(logs), "logs": logs}


@app.get("/health")
def health():
    return {"status": "ok"}
