# Friction Analysis System
## Vendor Service — Case Study & Architecture Specification

---

## System Pipeline Overview

The Friction Analysis System processes both backend error signals and frontend user behaviour signals through a multi-agent pipeline, culminating in actionable, prioritised engineering and product tickets.

```
        ┌─────────────────────┐     ┌──────────────────────────┐
Step 1  │    Error Agent      │     │  User Interaction Agent   │
        │  (backend signals)  │     │   (behavioural signals)   │
        │                     │     │                           │
        │  Prometheus MCP  ──▶│     │  Clickstream Pipeline  ──▶│
        │  Telemetry MCP   ──▶│     │  (preprocessing)          │
        │  Product Docs    ──▶│     │  Product Docs          ──▶│
        └────────┬────────────┘     └────────────┬──────────────┘
                 │                               │
                 │   No cross-agent access       │
                 └──────────────┬────────────────┘
                                ↓
Step 2                 Correlation Engine
                   (first point of mixing —
                  joins backend + UI signals)
                                ↓
Step 3            Correlation Summarizer Agent
                                ↓
Step 4               Prioritization Layer
                                ↓
Step 5     Code Analysis Agent [high priority only]
                                ↓
Step 6              Recommendation Layer
```

### Key Design Principle
The Error Agent and User Interaction Agent run **independently and in parallel**. They have no access to each other's outputs. Each analyses a different signal source (backend traces vs. frontend behaviour) and produces its own structured output. The **Correlation Engine is the first and only place these outputs are combined.**

---

## 1. Error Agent

The Error Agent detects and characterises API-level failures using telemetry and trace data. It operates in three sequential steps.

---

### Step 1 — Detect Error Groups from Prometheus

The agent queries Prometheus (via MCP) for raw API log lines and groups them into error candidates. For the demo, raw logs are read from a local data folder and exposed through a REST API integrated as an MCP.

**Input Log Format**
```json
{
  "timestamp": "2026-04-05T05:59:40.824Z",
  "service": "vendor",
  "api": "POST /api/vendors",
  "status_code": 400,
  "duration_ms": 74.33,
  "success": false
}
```

**Agent Output Schema**
```json
{
  "run_id": "",
  "analysis_window": {
    "start": "",
    "end": ""
  },
  "baseline_window": "",
  "api_issue_candidates": []
}
```

**API Issue Candidate Schema**
```json
{
  "service_name": "",
  "api_name": "",
  "timeframe": {
    "start": "",
    "end": "",
    "duration_minutes": ""
  },
  "metrics": {
    "request_count": "",
    "failure_count": "",
    "error_rate": "",
    "status_code_breakdown": {}
  }
}
```

---

### Step 2 — Call Telemetry MCP

For each error group identified in Step 1, the agent calls the Telemetry MCP with the service name, API name, timeframe, and status code to fetch and group distributed trace issues.

**Sample Telemetry Log**
```json
{
  "level": 50,
  "trace_id": "0f10791f-...",
  "service_name": "api-server",
  "api_name": "/api/vendors",
  "span_name": "POST /api/vendors",
  "span_status": "error",
  "error_flag": true,
  "error_message": "listen EADDRINUSE: address already in use :::8080",
  "exception_type": "Error",
  "status_code": 400,
  "duration_ms": 74.33
}
```

**Telemetry MCP Output Schema**
```json
{
  "grouped_trace_issues": [
    {
      "issue_signature": "",
      "trace_count": "",
      "error_message_pattern": "",
      "exception_type": ""
    }
  ]
}
```

---

### Step 3 — Enrich with Product Context

The agent looks up product documentation to map each error to a business funnel and step, assesses likely user-facing impact, and produces a brief technical analysis with a short recommendation.

**Product Context Schema**
```json
{
  "product_context": {
    "funnel_name": "",
    "funnel_step": "",
    "funnel_purpose": "",
    "business_criticality_hint": "",
    "likely_user_side_impact": ""
  }
}
```

**Final Error Agent Output Schema**
```json
{
  "issue_name": "",
  "issue_summary": "",
  "service_name": "",
  "api_endpoint": "",
  "timeframe": {
    "start": "",
    "end": "",
    "duration_minutes": ""
  },
  "telemetry_outputs": [
    {
      "issue_signature": "",
      "trace_count": "",
      "error_message_pattern": "",
      "exception_type": ""
    }
  ],
  "analysis": "",
  "recommendation": "",
  "impact_assessment": {
    "error_rate": "",
    "failure_count": "",
    "affected_funnel": "",
    "affected_step": "",
    "business_criticality_hint": "",
    "likely_user_side_impact": ""
  }
}
```

---

## 2. User Interaction Agent

The User Interaction Agent analyses clickstream data to surface friction patterns — instances where users struggled or failed to complete actions in the product.

### Input — Clickstream Data

```json
{
  "event_id": "evt_9a3f2c",
  "event_name": "discount_apply_clicked",
  "timestamp": "2024-11-12T14:23:11Z",
  "session_id": "sess_abc123",
  "user_id": "usr_789xyz",
  "page_url": "/checkout/discount",
  "page_referrer": "/checkout/cart",
  "properties": {
    "element_id": "btn_apply_discount",
    "error_code": "INVALID_CODE",
    "error_message": "The discount code entered is not valid",
    "attempt_number": 3,
    "value": "SAVE20"
  }
}
```

### Detection & Grouping Logic

- Flag any session where `attempt_number > 3` as a friction session.
- Group flagged sessions by `page_url` and `event_name`.
- Within each group, check that sessions form a continuous timeframe — only consecutive or near-consecutive sessions are merged into the same issue.

### Output Schema

```json
{
  "issue_name": "",
  "issue_summary": "",
  "page_url": "",
  "event_name": "",
  "timeframe": {
    "start": "",
    "end": "",
    "duration_minutes": ""
  },
  "analysis": "",
  "recommendation": "",
  "impact_assessment": {
    "users_affected": "",
    "sessions_affected": "",
    "affected_funnel": "",
    "affected_step": "",
    "business_criticality_hint": "",
    "likely_user_side_impact": ""
  }
}
```

---

## 3. Correlation Engine

The Correlation Engine receives outputs from both agents and groups related issues using a rule-based approach. Issues are grouped when they share the same **funnel**, **funnel step**, **timeframe**, and **service name**.

### Correlation Output Schema

```json
{
  "funnel_name": "Checkout",
  "funnel_step": "Discount Application",
  "group_timeframe": {
    "start": "...",
    "end": "..."
  },
  "service_hints": ["checkout-service"],
  "ui_issues": [
    {
      "issue_name": "...",
      "issue_summary": "...",
      "impact_assessment": {}
    }
  ],
  "error_issues": [
    {
      "issue_name": "...",
      "service_name": "...",
      "api_contract": "...",
      "telemetry_outputs": []
    }
  ]
}
```

---

## 4. Correlation Summarizer Agent

For each correlated group, this agent synthesises the combined signals into a structured summary — scoring severity, business criticality, and user impact across all dimensions.

### Scoring Dimensions

| Dimension | Description |
|---|---|
| `users_impacted` | Number of users affected |
| `user_blocking_score` | Degree to which the issue blocks task completion |
| `technical_severity_score` | Severity of the backend failure |
| `behavioural_severity_score` | Severity of detected friction behaviour |
| `business_criticality_score` | Business importance of the affected funnel step |

### Generated Summary Fields

| Field | Description |
|---|---|
| `overall_issue_summary` | High-level description of the combined issue |
| `impact_metric_summary` | Quantified impact rollup |
| `recommendation_summary` | Prioritised list of recommendations |
| `dependency_related` | Whether caused by an upstream dependency |
| `ui_behaviour_related` | Purely behavioural friction with no backend root cause |
| `backend_logs_missing` | UI signals suggest a backend issue but no error logs are available |
| `user_tracking_missing` | Backend errors exist but corresponding UI tracking is absent |

### Final Summarizer Output Schema

```json
{
  "funnel_name": "Checkout",
  "funnel_step": "Discount Application",
  "group_timeframe": { "start": "...", "end": "..." },
  "service_hints": ["checkout-service"],
  "ui_issues": [ { "...": "..." } ],
  "error_issues": [ { "...": "..." } ],
  "summary": {
    "overall_issue_summary": "",
    "recommendation_summary": [],
    "ui_behaviour_related": "",
    "backend_logs_missing": "",
    "user_tracking_missing": "",
    "impact_metric_summary": "",
    "dependency_related": "",
    "business_criticality_score": ""
  }
}
```

---

## 5. Prioritization Layer

Each correlated issue group is assigned a priority tag — **High**, **Medium**, or **Low** — using a weighted average of the five scoring dimensions listed above.

- High-priority issues are forwarded to the Code Analysis Agent.
- Medium and Low issues proceed directly to the Recommendation Layer.

---

## 6. Code Analysis Agent

A reusable MCP activated for high-priority issues. Shared across three entry points: **Friction Analysis System**, **GitHub PR Review**, and **Customer Support Flow**.

### Input Schema

```json
{
  "issue_summary": "",
  "telemetry_output": "",
  "analysis": "",
  "recommendation": "",
  "funnel_name": "",
  "funnel_step": "",
  "service": "",
  "api": "",
  "repository_name": ""
}
```

### Code Retrieval Strategy

Rather than a vector database, the agent fetches code directly from GitHub via MCP — always in sync with `main`, zero operational overhead.

1. Receive `{repository_name, service, api, funnel_step}` from the calling agent.
2. Open the repository via GitHub MCP and read the **Code Structure Document** — a per-repo file mapping services and endpoints to folder paths.
3. Resolve the exact folder and file path for the relevant service and API.
4. Fetch the relevant source files directly from GitHub.
5. Parse files in-context and identify the root cause and fix recommendation.

> **Fallback:** If the path cannot be resolved from the Code Structure Document, the agent falls back to GitHub's code search API before failing gracefully.

### Output Schema

```json
{
  "repo_name": "",
  "folder_path": "",
  "fix_recommendation": ""
}
```

---

## 7. Final System Output

The complete output of the pipeline — after prioritisation and code analysis — is a unified JSON document per correlated issue group.

```json
{
  "funnel_name": "Checkout",
  "funnel_step": "Discount Application",
  "group_timeframe": { "start": "...", "end": "..." },
  "service_hints": ["checkout-service"],
  "ui_issues": [
    {
      "issue_name": "...",
      "issue_summary": "...",
      "impact_assessment": {}
    }
  ],
  "error_issues": [
    {
      "issue_name": "...",
      "service_name": "...",
      "api_contract": "...",
      "telemetry_outputs": []
    }
  ],
  "summary": {
    "overall_issue_summary": "",
    "recommendation_summary": [],
    "ui_behaviour_related": "",
    "backend_logs_missing": "",
    "user_tracking_missing": "",
    "impact_metric_summary": "",
    "priority_tag": "",
    "code_analysis": {
      "repo_name": "",
      "folder_path": "[after MVP]",
      "function_name": "",
      "code_fix_recommendation": ""
    }
  }
}
```

---

## 8. Recommendation Layer — Ticket Generation

The final step generates a list of actionable tickets for each issue. Each ticket is routed to the appropriate team based on the issue's characteristics. All tickets are logged to `jira.log`.

### Ticket Schema

```json
{
  "ticket_id": "",
  "priority_tag": "",
  "team": "",
  "issue_summary": "",
  "issue_reference_id": "",
  "issue_analysis": "",
  "replication_steps": "",
  "recommendation": ""
}
```

### Routing Rules

| Condition | Tickets Created |
|---|---|
| UI behaviour only (no backend errors) | Product ticket only — no Engineering or Data tickets |
| Error logging is missing | Engineering ticket to improve error logging at affected steps |
| UI tracking is missing | Data ticket with suggestions for improved event tracking |
| Standard issue | Up to three tickets: Engineering, Product, and/or Data |

> Maximum of **3 tickets per issue** (one per team). Fewer tickets are created when the issue context does not warrant it.

Note: All the initial data that we are consuming - prometheus, telemetry and UI clickstream will be added in a folder called Data

