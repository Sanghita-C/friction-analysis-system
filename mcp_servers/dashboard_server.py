"""
Dashboard Server — Friction Analysis Jira Board
-------------------------------------------------
Serves a Jira-style ticket board at http://localhost:8003

GET /           → HTML board UI
GET /api/tickets → Tickets parsed from output/logs/jira.log
"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse

app = FastAPI(title="Friction Analysis Dashboard")

JIRA_LOG = Path(__file__).parent.parent / "output" / "logs" / "jira.log"

SINGLE_LINE_FIELDS = {
    "Ticket ID    :": "ticket_id",
    "Team         :": "team",
    "Priority     :": "priority_tag",
    "Reference    :": "issue_reference_id",
    "Summary      :": "issue_summary",
}

MULTI_LINE_SECTIONS = [
    ("Analysis:",          "issue_analysis"),
    ("Replication Steps:", "replication_steps"),
    ("Recommendation:",    "recommendation"),
]


def _parse_block(block: str) -> dict | None:
    """Parse one ticket block from jira.log into a dict."""
    if "Ticket ID" not in block:
        return None

    ticket: dict = {}

    # Single-line fields
    for line in block.splitlines():
        for prefix, field in SINGLE_LINE_FIELDS.items():
            if line.startswith(prefix):
                ticket[field] = line[len(prefix):].strip()

    # Multi-line sections — each ends where the next section header starts
    for i, (header, field) in enumerate(MULTI_LINE_SECTIONS):
        if header not in block:
            continue
        start = block.index(header) + len(header)
        # End = start of the next section header (if any)
        end = len(block)
        for next_header, _ in MULTI_LINE_SECTIONS[i + 1:]:
            if next_header in block[start:]:
                end = start + block[start:].index(next_header)
                break
        ticket[field] = block[start:end].strip()

    return ticket if ticket.get("ticket_id") else None


def load_tickets() -> list[dict]:
    if not JIRA_LOG.exists():
        return []

    content = JIRA_LOG.read_text(encoding="utf-8")

    # Split by ticket separator (─ × 70) to isolate individual ticket blocks
    TICKET_SEP = "─" * 70
    blocks = content.split(TICKET_SEP)

    tickets = []
    seen_ids: set[str] = set()

    for block in blocks:
        ticket = _parse_block(block.strip())
        if ticket and ticket["ticket_id"] not in seen_ids:
            tickets.append(ticket)
            seen_ids.add(ticket["ticket_id"])

    return tickets


@app.get("/api/tickets")
def get_tickets():
    return JSONResponse(content=load_tickets())


@app.get("/", response_class=HTMLResponse)
def board():
    return HTMLResponse(content=HTML)


# ── Board HTML ────────────────────────────────────────────────────────────────
HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1.0"/>
<title>Friction Board</title>
<style>
  :root {
    --blue-dark:  #0052cc;
    --blue-mid:   #0065ff;
    --sidebar-bg: #1c2b41;
    --nav-bg:     #253858;
    --body-bg:    #f4f5f7;
    --card-bg:    #ffffff;
    --border:     #dfe1e6;
    --text-main:  #172b4d;
    --text-sub:   #5e6c84;
    --high:       #de350b;
    --medium:     #ff8b00;
    --low:        #36b37e;
    --eng-col:    #ebf0ff;
    --prd-col:    #f3f0ff;
    --dat-col:    #e3fcef;
    --eng-hdr:    #0052cc;
    --prd-hdr:    #6554c0;
    --dat-hdr:    #00875a;
  }

  * { box-sizing: border-box; margin: 0; padding: 0; }

  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: var(--body-bg);
    color: var(--text-main);
    display: flex;
    flex-direction: column;
    height: 100vh;
  }

  /* ── Top nav ── */
  .topnav {
    background: var(--nav-bg);
    height: 48px;
    display: flex;
    align-items: center;
    padding: 0 16px;
    gap: 12px;
    flex-shrink: 0;
  }
  .topnav .logo {
    display: flex;
    align-items: center;
    gap: 8px;
    color: #fff;
    font-size: 15px;
    font-weight: 700;
    letter-spacing: -0.2px;
  }
  .topnav .logo svg { width: 28px; height: 28px; }
  .topnav .breadcrumb {
    color: #a8b8d8;
    font-size: 13px;
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .topnav .breadcrumb span { color: #fff; font-weight: 500; }
  .topnav .spacer { flex: 1; }
  .topnav .badge {
    background: var(--blue-mid);
    color: #fff;
    font-size: 11px;
    font-weight: 600;
    padding: 2px 8px;
    border-radius: 3px;
  }

  /* ── Sub nav / controls ── */
  .controls {
    background: #fff;
    border-bottom: 1px solid var(--border);
    padding: 10px 20px;
    display: flex;
    align-items: center;
    gap: 16px;
    flex-shrink: 0;
  }
  .controls h1 { font-size: 20px; font-weight: 700; color: var(--text-main); }
  .controls .spacer { flex: 1; }
  .filter-label { font-size: 12px; color: var(--text-sub); font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; }
  .filter-btns { display: flex; gap: 6px; }
  .filter-btn {
    border: 1px solid var(--border);
    background: #fff;
    border-radius: 3px;
    padding: 4px 12px;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
    color: var(--text-sub);
    transition: all 0.15s;
  }
  .filter-btn:hover { background: #f4f5f7; }
  .filter-btn.active { background: var(--blue-dark); color: #fff; border-color: var(--blue-dark); }
  .filter-btn.high.active   { background: var(--high);   border-color: var(--high);   }
  .filter-btn.medium.active { background: var(--medium); border-color: var(--medium); }
  .filter-btn.low.active    { background: var(--low);    border-color: var(--low);    }

  .ticket-count {
    font-size: 12px;
    color: var(--text-sub);
    background: #f4f5f7;
    border-radius: 3px;
    padding: 4px 10px;
  }

  /* ── Board ── */
  .board {
    flex: 1;
    display: flex;
    gap: 16px;
    padding: 20px;
    overflow-x: auto;
    overflow-y: hidden;
  }

  .column {
    flex: 1;
    min-width: 300px;
    max-width: 420px;
    display: flex;
    flex-direction: column;
    gap: 0;
  }

  .col-header {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 10px 14px;
    border-radius: 6px 6px 0 0;
    font-size: 13px;
    font-weight: 700;
    letter-spacing: 0.3px;
    text-transform: uppercase;
  }
  .col-header.Engineering { background: var(--eng-hdr); color: #fff; }
  .col-header.Product     { background: var(--prd-hdr); color: #fff; }
  .col-header.Data        { background: var(--dat-hdr); color: #fff; }
  .col-header .count {
    margin-left: auto;
    background: rgba(255,255,255,0.25);
    border-radius: 10px;
    padding: 1px 8px;
    font-size: 11px;
  }

  .col-body {
    flex: 1;
    overflow-y: auto;
    padding: 10px;
    border-radius: 0 0 6px 6px;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .col-body.Engineering { background: var(--eng-col); }
  .col-body.Product     { background: var(--prd-col); }
  .col-body.Data        { background: var(--dat-col); }

  .empty-col {
    color: var(--text-sub);
    font-size: 13px;
    text-align: center;
    padding: 24px 0;
    font-style: italic;
  }

  /* ── Card ── */
  .card {
    background: var(--card-bg);
    border-radius: 4px;
    border: 1px solid var(--border);
    border-left: 4px solid;
    padding: 12px 14px;
    cursor: pointer;
    transition: box-shadow 0.15s, transform 0.1s;
    position: relative;
  }
  .card:hover { box-shadow: 0 4px 12px rgba(9,30,66,0.15); transform: translateY(-1px); }
  .card.High   { border-left-color: var(--high);   }
  .card.Medium { border-left-color: var(--medium); }
  .card.Low    { border-left-color: var(--low);    }

  .card-top {
    display: flex;
    align-items: center;
    gap: 8px;
    margin-bottom: 8px;
  }
  .ticket-id {
    font-size: 11px;
    font-weight: 700;
    color: var(--blue-dark);
    font-family: monospace;
    letter-spacing: 0.3px;
  }
  .priority-chip {
    font-size: 10px;
    font-weight: 700;
    padding: 1px 6px;
    border-radius: 2px;
    text-transform: uppercase;
    letter-spacing: 0.5px;
  }
  .priority-chip.High   { background: #ffebe6; color: var(--high);   }
  .priority-chip.Medium { background: #fff7e6; color: var(--medium); }
  .priority-chip.Low    { background: #e3fcef; color: var(--low);    }

  .card-summary {
    font-size: 13px;
    line-height: 1.45;
    color: var(--text-main);
    display: -webkit-box;
    -webkit-line-clamp: 3;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }
  .card-footer {
    margin-top: 10px;
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .ref-tag {
    font-size: 10px;
    background: #f4f5f7;
    border: 1px solid var(--border);
    border-radius: 3px;
    padding: 2px 6px;
    color: var(--text-sub);
    font-family: monospace;
  }

  /* ── Modal ── */
  .modal-overlay {
    display: none;
    position: fixed;
    inset: 0;
    background: rgba(9,30,66,0.54);
    z-index: 100;
    justify-content: center;
    align-items: flex-start;
    padding: 40px 20px;
    overflow-y: auto;
  }
  .modal-overlay.open { display: flex; }

  .modal {
    background: #fff;
    border-radius: 6px;
    width: 100%;
    max-width: 780px;
    box-shadow: 0 8px 40px rgba(9,30,66,0.25);
    overflow: hidden;
    margin: auto;
  }

  .modal-header {
    padding: 20px 24px 16px;
    border-bottom: 1px solid var(--border);
    display: flex;
    align-items: flex-start;
    gap: 12px;
  }
  .modal-header .accent { width: 5px; border-radius: 3px; flex-shrink: 0; align-self: stretch; }
  .modal-header .accent.High   { background: var(--high);   }
  .modal-header .accent.Medium { background: var(--medium); }
  .modal-header .accent.Low    { background: var(--low);    }
  .modal-title-block { flex: 1; }
  .modal-meta { display: flex; align-items: center; gap: 8px; margin-bottom: 6px; }
  .modal-title { font-size: 17px; font-weight: 700; line-height: 1.4; color: var(--text-main); }
  .close-btn {
    background: none;
    border: none;
    cursor: pointer;
    color: var(--text-sub);
    font-size: 20px;
    padding: 0 4px;
    line-height: 1;
    flex-shrink: 0;
  }
  .close-btn:hover { color: var(--text-main); }

  .modal-body { padding: 20px 24px; display: flex; flex-direction: column; gap: 20px; }

  .section-label {
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.7px;
    color: var(--text-sub);
    margin-bottom: 8px;
  }
  .section-content {
    font-size: 13.5px;
    line-height: 1.65;
    color: var(--text-main);
    white-space: pre-wrap;
    word-break: break-word;
  }
  .section-content code {
    background: #f4f5f7;
    border-radius: 3px;
    padding: 1px 5px;
    font-size: 12px;
    font-family: monospace;
  }

  /* scrollbar */
  .col-body::-webkit-scrollbar { width: 4px; }
  .col-body::-webkit-scrollbar-track { background: transparent; }
  .col-body::-webkit-scrollbar-thumb { background: rgba(0,0,0,0.15); border-radius: 2px; }
</style>
</head>
<body>

<!-- Top nav -->
<nav class="topnav">
  <div class="logo">
    <svg viewBox="0 0 32 32" fill="none">
      <rect width="32" height="32" rx="6" fill="#0052cc"/>
      <path d="M8 24L16 8l8 16" stroke="#fff" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>
      <circle cx="16" cy="17" r="2" fill="#4c9aff"/>
    </svg>
    Friction Board
  </div>
  <div class="breadcrumb">/ <span>Friction Analysis</span> / Board</div>
  <div class="spacer"></div>
  <div class="badge">LIVE</div>
</nav>

<!-- Controls -->
<div class="controls">
  <h1>Active Issues</h1>
  <div class="spacer"></div>
  <span class="filter-label">Priority</span>
  <div class="filter-btns">
    <button class="filter-btn active" data-filter="all">All</button>
    <button class="filter-btn high"   data-filter="High">High</button>
    <button class="filter-btn medium" data-filter="Medium">Medium</button>
    <button class="filter-btn low"    data-filter="Low">Low</button>
  </div>
  <div class="ticket-count" id="ticket-count">— tickets</div>
</div>

<!-- Board -->
<div class="board" id="board">
  <div class="column" id="col-Engineering">
    <div class="col-header Engineering">
      <span>Engineering</span>
      <span class="count" id="cnt-Engineering">0</span>
    </div>
    <div class="col-body Engineering" id="cards-Engineering"></div>
  </div>
  <div class="column" id="col-Product">
    <div class="col-header Product">
      <span>Product</span>
      <span class="count" id="cnt-Product">0</span>
    </div>
    <div class="col-body Product" id="cards-Product"></div>
  </div>
  <div class="column" id="col-Data">
    <div class="col-header Data">
      <span>Data</span>
      <span class="count" id="cnt-Data">0</span>
    </div>
    <div class="col-body Data" id="cards-Data"></div>
  </div>
</div>

<!-- Modal -->
<div class="modal-overlay" id="modal-overlay">
  <div class="modal" id="modal">
    <div class="modal-header">
      <div class="accent" id="modal-accent"></div>
      <div class="modal-title-block">
        <div class="modal-meta" id="modal-meta"></div>
        <div class="modal-title" id="modal-title"></div>
      </div>
      <button class="close-btn" id="modal-close">✕</button>
    </div>
    <div class="modal-body">
      <div>
        <div class="section-label">Analysis</div>
        <div class="section-content" id="modal-analysis"></div>
      </div>
      <div>
        <div class="section-label">Replication Steps</div>
        <div class="section-content" id="modal-steps"></div>
      </div>
      <div>
        <div class="section-label">Recommendation</div>
        <div class="section-content" id="modal-recommendation"></div>
      </div>
    </div>
  </div>
</div>

<script>
let allTickets = [];
let activeFilter = 'all';

const TEAMS = ['Engineering', 'Product', 'Data'];

function priorityOrder(p) { return p === 'High' ? 0 : p === 'Medium' ? 1 : 2; }

function renderBoard(filter) {
  const visible = filter === 'all'
    ? allTickets
    : allTickets.filter(t => t.priority_tag === filter);

  let total = 0;

  TEAMS.forEach(team => {
    const cards = visible
      .filter(t => t.team === team)
      .sort((a, b) => priorityOrder(a.priority_tag) - priorityOrder(b.priority_tag));

    const container = document.getElementById('cards-' + team);
    const counter   = document.getElementById('cnt-' + team);
    counter.textContent = cards.length;
    total += cards.length;

    container.innerHTML = '';

    if (cards.length === 0) {
      container.innerHTML = '<div class="empty-col">No tickets</div>';
      return;
    }

    cards.forEach(t => {
      const card = document.createElement('div');
      card.className = 'card ' + t.priority_tag;
      card.innerHTML = `
        <div class="card-top">
          <span class="ticket-id">${t.ticket_id}</span>
          <span class="priority-chip ${t.priority_tag}">${t.priority_tag}</span>
        </div>
        <div class="card-summary">${escHtml(t.issue_summary)}</div>
        <div class="card-footer">
          <span class="ref-tag">${escHtml(t.issue_reference_id || '')}</span>
        </div>`;
      card.addEventListener('click', () => openModal(t));
      container.appendChild(card);
    });
  });

  document.getElementById('ticket-count').textContent =
    total + ' ticket' + (total !== 1 ? 's' : '');
}

function openModal(t) {
  document.getElementById('modal-accent').className = 'accent ' + t.priority_tag;
  document.getElementById('modal-meta').innerHTML = `
    <span class="ticket-id">${t.ticket_id}</span>
    <span class="priority-chip ${t.priority_tag}">${t.priority_tag}</span>
    <span class="ref-tag">${escHtml(t.issue_reference_id || '')}</span>`;
  document.getElementById('modal-title').textContent = t.issue_summary;
  document.getElementById('modal-analysis').textContent = t.issue_analysis || '—';
  document.getElementById('modal-steps').textContent = t.replication_steps || '—';
  document.getElementById('modal-recommendation').textContent = t.recommendation || '—';
  document.getElementById('modal-overlay').classList.add('open');
}

function closeModal() {
  document.getElementById('modal-overlay').classList.remove('open');
}

function escHtml(s) {
  return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}

// Filter buttons
document.querySelectorAll('.filter-btn').forEach(btn => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('.filter-btn').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    activeFilter = btn.dataset.filter;
    renderBoard(activeFilter);
  });
});

// Close modal
document.getElementById('modal-close').addEventListener('click', closeModal);
document.getElementById('modal-overlay').addEventListener('click', e => {
  if (e.target === document.getElementById('modal-overlay')) closeModal();
});
document.addEventListener('keydown', e => { if (e.key === 'Escape') closeModal(); });

// Load data
fetch('/api/tickets')
  .then(r => r.json())
  .then(data => {
    allTickets = data;
    renderBoard('all');
  })
  .catch(() => {
    document.getElementById('ticket-count').textContent = 'Failed to load tickets';
  });
</script>
</body>
</html>"""
