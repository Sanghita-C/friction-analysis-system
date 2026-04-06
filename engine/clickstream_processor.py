"""
Clickstream Preprocessing Pipeline
------------------------------------
Reads raw clickstream.log, reconstructs user sessions, applies friction
detection rules, and groups friction sessions into structured clusters
ready for the User Interaction Agent.

Friction detection rules:
  Rule 1 — attempt_number > 3 on any event        (spec rule)
  Rule 2 — any error event (e.g. vendor_create_error)  (temporary — remove once
            clickstream data is updated to include high attempt_number cases)
"""

import json
import logging
from collections import defaultdict
from datetime import datetime
from pathlib import Path

# ── Logging ─────────────────────────────────────────────────────────────────
logger = logging.getLogger("clickstream_processor")

DATA_FILE = Path(__file__).parent.parent / "data" / "clickstream.log"
OUTPUT_FILE = Path(__file__).parent.parent / "output" / "clickstream_friction_groups.json"

# Events that signal something went wrong for the user (Rule 2 — temporary)
ERROR_EVENT_NAMES = {
    "vendor_create_error",
    "bill_create_error",
    "payment_create_error",
    "form_submission_error",
    "api_error",
}



# ── Step 1: Parse raw log ───────────────────────────────────────────────────
def load_events() -> list[dict]:
    events = []
    with open(DATA_FILE) as f:
        for line in f:
            line = line.strip()
            if line:
                events.append(json.loads(line))
    events.sort(key=lambda e: e["timestamp"])
    logger.debug(f"Loaded {len(events)} raw clickstream events")
    return events


# ── Step 2: Reconstruct sessions ────────────────────────────────────────────
def reconstruct_sessions(events: list[dict]) -> dict[str, list[dict]]:
    sessions = defaultdict(list)
    for event in events:
        sessions[event["session_id"]].append(event)
    logger.debug(f"Reconstructed {len(sessions)} session(s)")
    return dict(sessions)


# ── Step 3: Detect friction per session ─────────────────────────────────────
def detect_friction(session_id: str, events: list[dict]) -> dict | None:
    friction_signals = []
    triggered_events = []

    for event in events:
        name    = event.get("event_name", "")
        attempt = event.get("attempt_number") or 0

        # Rule 1 — high attempt count (spec rule)
        if attempt > 3:
            friction_signals.append(f"attempt_number={attempt} on '{name}'")
            triggered_events.append(event)

        # Rule 2 — explicit error event (temporary until data is updated)
        if name in ERROR_EVENT_NAMES:
            friction_signals.append(f"error event '{name}' detected")
            triggered_events.append(event)

    if not friction_signals:
        return None

    # Dedup triggered events by event_id — multiple rules can flag the same event
    seen = set()
    unique_triggered = []
    for e in triggered_events:
        if e["event_id"] not in seen:
            seen.add(e["event_id"])
            unique_triggered.append(e)

    timestamps = [e["timestamp"] for e in events]

    return {
        "session_id":         session_id,
        "user_id":            events[0].get("user_id", "anonymous"),
        "start_time":         min(timestamps),
        "end_time":           max(timestamps),
        "event_count":        len(events),
        "friction_signals":   friction_signals,
        "primary_page_url":   unique_triggered[0].get("page_url", ""),
        "primary_event_name": unique_triggered[0].get("event_name", ""),
        "primary_error_code": next(
            (e.get("error_code") for e in unique_triggered if e.get("error_code")), None
        ),
        "max_attempt_number": max((e.get("attempt_number") or 0 for e in events), default=0),
        "error_details": [
            {k: v for k, v in {
                "event_name":     e.get("event_name"),
                "error_code":     e.get("error_code"),
                "error_message":  e.get("error_message"),
                "attempt_number": e.get("attempt_number"),
                "page_url":       e.get("page_url"),
                "timestamp":      e.get("timestamp"),
            }.items() if v is not None}
            for e in unique_triggered
            if e.get("event_name") in ERROR_EVENT_NAMES
        ],
    }


# ── Step 4: Group by page_url + event_name + error_code ─────────────────────
def group_friction_sessions(friction_sessions: list[dict]) -> list[dict]:
    """
    Group all friction sessions sharing the same page_url + event_name + error_code
    into one issue — regardless of time. Different users hitting the same bug at
    different times of day are the same problem and should be counted together.
    The timeframe spans earliest start → latest end across all sessions in the group.
    """
    buckets = defaultdict(list)
    for session in friction_sessions:
        key = (
            session["primary_page_url"],
            session["primary_event_name"],
            session.get("primary_error_code") or "no_error_code",
        )
        buckets[key].append(session)

    friction_groups = []

    for (page_url, event_name, error_code), sessions in buckets.items():
        sessions.sort(key=lambda s: s["start_time"])

        all_signals  = []
        all_errors   = []
        all_attempts = []

        for s in sessions:
            all_signals.extend(s["friction_signals"])
            all_errors.extend(s["error_details"])
            if s["max_attempt_number"]:
                all_attempts.append(s["max_attempt_number"])

        group_id = (
            f"{page_url}::{event_name}::{error_code}"
            if error_code != "no_error_code"
            else f"{page_url}::{event_name}"
        )
        friction_groups.append({
            "group_id":           group_id,
            "page_url":           page_url,
            "primary_event":      event_name,
            **( {"error_code": error_code} if error_code != "no_error_code" else {} ),
            "session_count":      len(sessions),
            "session_ids":        [s["session_id"] for s in sessions],
            "timeframe": {
                "start": sessions[0]["start_time"],
                "end":   sessions[-1]["end_time"],
            },
            "friction_signals":   list(set(all_signals)),
            "max_attempt_number": max(all_attempts) if all_attempts else 0,
            "error_events":       all_errors,
            "affected_pages":     list({s["primary_page_url"] for s in sessions}),
        })

    logger.debug(f"Produced {len(friction_groups)} friction group(s)")
    return friction_groups


# ── Main pipeline ────────────────────────────────────────────────────────────
def run_pipeline() -> list[dict]:
    logger.info("Clickstream pipeline starting")

    events           = load_events()
    sessions         = reconstruct_sessions(events)

    friction_sessions = []
    for session_id, session_events in sessions.items():
        result = detect_friction(session_id, session_events)
        if result:
            friction_sessions.append(result)
            logger.debug(f"Session {session_id[:8]}... flagged — signals: {result['friction_signals']}")
        else:
            logger.debug(f"Session {session_id[:8]}... clean — no friction detected")

    logger.info(f"{len(friction_sessions)}/{len(sessions)} session(s) flagged as friction")

    friction_groups = group_friction_sessions(friction_sessions)
    logger.info(f"Grouped into {len(friction_groups)} friction group(s)")

    return friction_groups


# ── Entry point ──────────────────────────────────────────────────────────────
if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG, format="%(asctime)s  %(levelname)-8s  %(message)s")
    groups = run_pipeline()

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(json.dumps(groups, indent=2))
    logger.info(f"Output written to: {OUTPUT_FILE}")

    print("\n── Clickstream Pipeline Output ──────────────────────────────────")
    print(json.dumps(groups, indent=2))
    print(f"\nOutput → {OUTPUT_FILE}")
