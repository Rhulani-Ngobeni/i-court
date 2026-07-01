


# =========================================
# iCourtPredict
# AI-Powered Court Case Scheduling System
# No pip installs needed
# Run: python icourtpredict.py
# =========================================

import http.server
import json
import csv
import io
import threading
import webbrowser
from urllib.parse import urlparse
from datetime import datetime, timedelta

# =========================================
# CORE ANALYTICS LOGIC
# =========================================

def analyse_cases(cases):
    if not cases:
        return {}

    total = len(cases)

    # Status breakdown
    status_counts = {}
    for c in cases:
        s = c.get("status", "Unknown").strip().title()
        status_counts[s] = status_counts.get(s, 0) + 1

    # Cases per court
    court_counts = {}
    for c in cases:
        court = c.get("court", "Unknown").strip()
        court_counts[court] = court_counts.get(court, 0) + 1

    # Cases per type
    type_counts = {}
    for c in cases:
        ct = c.get("case_type", "Unknown").strip().title()
        type_counts[ct] = type_counts.get(ct, 0) + 1

    # Delay analysis (days since filed)
    delays = []
    for c in cases:
        filed = c.get("date_filed", "")
        try:
            filed_dt = datetime.strptime(filed.strip(), "%Y-%m-%d")
            days = (datetime.today() - filed_dt).days
            delays.append(days)
        except:
            pass

    avg_delay = round(sum(delays) / len(delays), 1) if delays else 0
    max_delay = max(delays) if delays else 0
    backlog = len([d for d in delays if d > 180]) # > 6 months
    critical = len([d for d in delays if d > 365]) # > 1 year

    # Prosecutor workload
    prosecutor_counts = {}
    for c in cases:
        p = c.get("prosecutor", "Unknown").strip()
        prosecutor_counts[p] = prosecutor_counts.get(p, 0) + 1

    # Hearing predictions (rule-based estimation)
    predictions = []
    type_base_days = {
        "murder": 540, "rape": 480, "assault": 120, "fraud": 300,
        "theft": 90, "drug": 150, "robbery": 200, "corruption": 420,
        "traffic": 45, "civil": 180, "domestic violence": 160,
    }
    for c in cases:
        filed = c.get("date_filed", "")
        ct = c.get("case_type", "").lower().strip()
        court = c.get("court", "").strip()
        court_load = court_counts.get(court, 1)
        load_factor = 1 + (court_load / total) * 0.5
        base = type_base_days.get(ct, 180)
        predicted_days = int(base * load_factor)
        try:
            filed_dt = datetime.strptime(filed.strip(), "%Y-%m-%d")
            predicted_date = filed_dt + timedelta(days=predicted_days)
            predictions.append({
                **c,
                "predicted_hearing": predicted_date.strftime("%Y-%m-%d"),
                "days_until_hearing": max(0, (predicted_date - datetime.today()).days),
                "days_waiting": (datetime.today() - filed_dt).days,
                "risk": "Critical" if (datetime.today() - filed_dt).days > 365
                        else "High" if (datetime.today() - filed_dt).days > 180
                        else "Medium" if (datetime.today() - filed_dt).days > 90
                        else "Low"
            })
        except:
            predictions.append({**c, "predicted_hearing": "N/A", "days_until_hearing": 0, "days_waiting": 0, "risk": "Unknown"})

    # Sort by risk
    risk_order = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3, "Unknown": 4}
    predictions.sort(key=lambda x: risk_order.get(x["risk"], 4))

    # Delay buckets
    delay_buckets = {
        "0-30 days": len([d for d in delays if d <= 30]),
        "31-90 days": len([d for d in delays if 31 <= d <= 90]),
        "91-180 days": len([d for d in delays if 91 <= d <= 180]),
        "181-365 days": len([d for d in delays if 181 <= d <= 365]),
        "365+ days": len([d for d in delays if d > 365]),
    }

    return {
        "total": total,
        "avg_delay": avg_delay,
        "max_delay": max_delay,
        "backlog": backlog,
        "critical": critical,
        "status_counts": status_counts,
        "court_counts": court_counts,
        "type_counts": type_counts,
        "prosecutor_counts": prosecutor_counts,
        "delay_buckets": delay_buckets,
        "predictions": predictions[:50], # top 50
    }


# =========================================
# CSV PARSER
# =========================================

def parse_csv(text):
    reader = csv.DictReader(io.StringIO(text.strip()))
    cases = []

    # Normalise column names
    col_map = {
        "case_number": ["case_number","case no","case number","case#","casenumber","id"],
        "case_type": ["case_type","case type","type","offence","offense","charge","casetype"],
        "court": ["court","court name","courthouse","venue","location"],
        "prosecutor": ["prosecutor","prosecutor name","attorney","advocate","counsel","assigned to"],
        "date_filed": ["date_filed","date filed","filed","filing date","date","filed date","datefile"],
        "status": ["status","case status","state","outcome"],
    }

    rows = list(reader)
    if not rows:
        return []

    # Map actual headers to our keys
    actual_headers = {h.strip().lower(): h for h in (rows[0].keys() if rows else [])}
    mapping = {}
    for our_key, variants in col_map.items():
        for v in variants:
            if v in actual_headers:
                mapping[our_key] = actual_headers[v]
                break

    for row in rows:
        case = {}
        for our_key, original_header in mapping.items():
            case[our_key] = row.get(original_header, "").strip()
        if case.get("case_number") or case.get("case_type"):
            cases.append(case)

    return cases


# =========================================
# HTML UI
# =========================================

HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>iCourtPredict</title>
<link href="https://fonts.googleapis.com/css2?family=DM+Mono:wght@400;500&family=DM+Sans:wght@400;500;600;700&family=Space+Mono:wght@700&display=swap" rel="stylesheet"/>
<style>
*{box-sizing:border-box;margin:0;padding:0}
:root{
  --bg:#06080f;--surface:#0d1117;--card:#131920;--border:#1e2a38;
  --text:#e8edf4;--muted:#5a7a9a;
  --blue:#3b82f6;--blue-dim:rgba(59,130,246,.12);
  --green:#22c55e;--green-dim:rgba(34,197,94,.12);
  --amber:#f59e0b;--amber-dim:rgba(245,158,11,.12);
  --red:#ef4444;--red-dim:rgba(239,68,68,.12);
  --purple:#a78bfa;--purple-dim:rgba(167,139,250,.12);
  --low:var(--green);--medium:var(--amber);--high:#f97316;--critical:var(--red);
}
body{background:var(--bg);color:var(--text);font-family:'DM Sans',sans-serif;min-height:100vh;padding-bottom:80px}

.header{border-bottom:1px solid var(--border);padding:16px 32px;display:flex;align-items:center;justify-content:space-between}
.logo-wrap{display:flex;align-items:center;gap:12px}
.logo{width:36px;height:36px;border-radius:10px;background:linear-gradient(135deg,#1d4ed8,#3b82f6);display:flex;align-items:center;justify-content:center;font-size:18px}
.brand{font-size:16px;font-weight:700;letter-spacing:-.02em}
.tagline{font-size:10px;color:var(--muted);font-family:'DM Mono',monospace;letter-spacing:.06em;text-transform:uppercase}
.btn-ghost{background:transparent;border:1px solid var(--border);border-radius:8px;color:var(--muted);padding:7px 16px;font-size:13px;font-family:'DM Mono',monospace;cursor:pointer}
.btn-ghost:hover{border-color:var(--blue);color:var(--blue)}

.main{max-width:900px;margin:0 auto;padding:32px 24px}
.card{background:var(--card);border:1px solid var(--border);border-radius:16px;padding:24px;margin-bottom:22px}
.card-title{font-size:11px;font-weight:600;color:var(--muted);letter-spacing:.1em;text-transform:uppercase;font-family:'DM Mono',monospace;margin-bottom:18px}

input[type=text],input[type=number],input[type=password],select{background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:10px 14px;color:var(--text);font-family:'DM Mono',monospace;font-size:14px;outline:none;transition:border-color .2s;width:100%}
input:focus,select:focus{border-color:var(--blue)}
input::placeholder{color:var(--muted)}
select option{background:var(--card)}
label{font-size:11px;letter-spacing:.1em;text-transform:uppercase;color:var(--muted);font-family:'DM Mono',monospace;display:block;margin-bottom:6px}
button{cursor:pointer;transition:opacity .15s,transform .1s;font-family:'DM Sans',sans-serif}
button:hover{opacity:.88} button:active{transform:scale(.97)}

/* drop zone */
.drop-zone{border:2px dashed var(--border);border-radius:12px;padding:44px 24px;text-align:center;transition:all .2s;cursor:pointer;position:relative}
.drop-zone:hover,.drop-zone.over{border-color:var(--blue);background:var(--blue-dim)}
.drop-zone input[type=file]{position:absolute;inset:0;opacity:0;cursor:pointer;width:100%;height:100%}
.drop-icon{font-size:38px;margin-bottom:10px}
.drop-title{font-size:16px;font-weight:600;margin-bottom:4px}
.drop-sub{font-size:12px;color:var(--muted);font-family:'DM Mono',monospace}
.file-pill{display:flex;align-items:center;gap:10px;background:var(--blue-dim);border:1px solid rgba(59,130,246,.3);border-radius:10px;padding:10px 14px;margin-top:12px}
.file-pill-name{flex:1;font-size:13px;font-family:'DM Mono',monospace;color:var(--blue)}
.btn-x{background:transparent;border:none;color:var(--muted);font-size:18px;line-height:1}
.btn-x:hover{color:var(--red)}

.status-msg{display:flex;align-items:center;gap:10px;padding:11px 14px;border-radius:10px;font-size:13px;font-family:'DM Mono',monospace;margin-top:12px}
.status-msg.ok{background:var(--green-dim);border:1px solid rgba(34,197,94,.25);color:var(--green)}
.status-msg.err{background:var(--red-dim);border:1px solid rgba(239,68,68,.25);color:var(--red)}
.status-msg.info{background:var(--blue-dim);border:1px solid rgba(59,130,246,.25);color:var(--blue)}

/* manual form grid */
.form-grid-3{display:grid;grid-template-columns:1fr 1fr 1fr;gap:12px;margin-bottom:12px}
.form-grid-2{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-bottom:14px}
.btn-add{background:var(--blue);color:#fff;border:none;border-radius:8px;padding:10px 20px;font-weight:700;font-size:14px}
.btn-gen{width:100%;background:linear-gradient(135deg,#1d4ed8,#3b82f6);color:#fff;border:none;border-radius:12px;padding:14px;font-weight:700;font-size:16px;letter-spacing:-.01em}
.empty-msg{text-align:center;padding:50px 0;color:var(--muted);font-family:'DM Mono',monospace;font-size:13px}

/* case rows */
.c-row{display:flex;align-items:center;gap:10px;padding:10px 14px;background:var(--surface);border-radius:9px;border:1px solid var(--border);margin-bottom:7px;flex-wrap:wrap}
.c-num{font-size:11px;color:var(--muted);font-family:'DM Mono',monospace;min-width:22px}
.c-id{font-size:12px;font-family:'DM Mono',monospace;color:var(--blue);min-width:90px}
.c-type{font-size:13px;font-weight:600;flex:1;min-width:80px}
.c-court{font-size:12px;color:var(--muted);font-family:'DM Mono',monospace;min-width:80px}
.c-date{font-size:12px;font-family:'DM Mono',monospace;color:var(--muted)}
.btn-del{background:transparent;border:none;color:var(--muted);font-size:17px}
.btn-del:hover{color:var(--red)}

/* dashboard stats */
.stats-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:22px}
.stat-card{background:var(--card);border-radius:12px;padding:16px 18px}
.stat-label{font-size:10px;letter-spacing:.12em;text-transform:uppercase;color:var(--muted);font-family:'DM Mono',monospace;margin-bottom:4px}
.stat-value{font-size:26px;font-weight:700;font-family:'Space Mono',monospace}
.stat-sub{font-size:11px;color:var(--muted);font-family:'DM Mono',monospace;margin-top:2px}

/* viz */
.viz-grid{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-bottom:22px}
.viz-card{background:var(--card);border:1px solid var(--border);border-radius:14px;padding:20px}
.viz-title{font-size:11px;font-weight:600;color:var(--muted);letter-spacing:.08em;text-transform:uppercase;font-family:'DM Mono',monospace;margin-bottom:16px}
.donut-wrap{display:flex;flex-direction:column;align-items:center;gap:14px}
.donut-legend{display:flex;flex-direction:column;gap:7px;width:100%}
.donut-item{display:flex;align-items:center;gap:8px;font-size:12px;font-family:'DM Mono',monospace}
.donut-swatch{width:10px;height:10px;border-radius:3px;flex-shrink:0}
.donut-label{flex:1;color:var(--muted)}
.bc-row{display:flex;align-items:center;gap:8px;margin-bottom:8px}
.bc-label{font-size:11px;font-family:'DM Mono',monospace;color:var(--muted);min-width:80px;text-align:right}
.bc-track{flex:1;height:20px;background:var(--surface);border-radius:5px;overflow:hidden}
.bc-fill{height:100%;border-radius:5px;transition:width .6s ease;display:flex;align-items:center;padding-left:7px}
.bc-num{font-size:11px;font-family:'DM Mono',monospace;color:#fff;font-weight:700}

/* risk badge */
.risk{display:inline-block;padding:2px 9px;border-radius:99px;font-size:11px;font-family:'DM Mono',monospace;font-weight:600}
.risk.Low{background:var(--green-dim);color:var(--green);border:1px solid rgba(34,197,94,.3)}
.risk.Medium{background:var(--amber-dim);color:var(--amber);border:1px solid rgba(245,158,11,.3)}
.risk.High{background:rgba(249,115,22,.12);color:#f97316;border:1px solid rgba(249,115,22,.3)}
.risk.Critical{background:var(--red-dim);color:var(--red);border:1px solid rgba(239,68,68,.3)}

/* prediction table */
.pred-table{width:100%;border-collapse:collapse;font-size:13px}
.pred-table th{text-align:left;font-size:10px;letter-spacing:.1em;text-transform:uppercase;color:var(--muted);font-family:'DM Mono',monospace;padding:0 10px 10px;border-bottom:1px solid var(--border)}
.pred-table td{padding:10px;border-bottom:1px solid var(--border);font-family:'DM Mono',monospace;font-size:12px}
.pred-table tr:last-child td{border-bottom:none}
.pred-table tr:hover td{background:var(--surface)}

/* AI chat */
.key-banner{background:var(--blue-dim);border:1px solid rgba(59,130,246,.3);border-radius:12px;padding:16px 18px;margin-bottom:16px}
.key-row{display:flex;gap:10px;align-items:flex-end;margin-top:10px}
.key-row input{flex:1}
.btn-save-key{background:var(--blue);color:#fff;border:none;border-radius:8px;padding:10px 16px;font-weight:700;font-size:13px;white-space:nowrap}
.key-ok{display:flex;align-items:center;gap:7px;font-size:13px;font-family:'DM Mono',monospace;color:var(--green);margin-top:8px}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:14px}
.chip{background:var(--surface);border:1px solid var(--border);border-radius:99px;padding:6px 13px;font-size:12px;color:var(--muted);font-family:'DM Mono',monospace}
.chip:hover{border-color:var(--blue);color:var(--blue)}
.chat-box{display:flex;flex-direction:column;gap:10px;max-height:320px;overflow-y:auto;margin-bottom:12px}
.chat-msg{padding:11px 13px;border-radius:10px;font-size:13px;line-height:1.65;max-width:92%;white-space:pre-wrap}
.chat-msg.user{background:var(--blue-dim);border:1px solid rgba(59,130,246,.3);align-self:flex-end}
.chat-msg.ai{background:var(--surface);border:1px solid var(--border);align-self:flex-start}
.chat-msg.error{background:var(--red-dim);border:1px solid rgba(239,68,68,.3);color:var(--red)}
.chat-row{display:flex;gap:10px}
.chat-row input{flex:1}
.btn-send{background:var(--blue);color:#fff;border:none;border-radius:8px;padding:0 18px;font-weight:700}
.btn-send:disabled{opacity:.4;cursor:not-allowed}
.typing span{width:6px;height:6px;border-radius:50%;background:var(--blue);display:inline-block;animation:bob 1.1s infinite;margin:0 2px}
.typing span:nth-child(2){animation-delay:.15s}.typing span:nth-child(3){animation-delay:.3s}
@keyframes bob{0%,60%,100%{transform:translateY(0);opacity:.5}30%{transform:translateY(-5px);opacity:1}}

/* tabs */
.tabs{display:flex;gap:8px;margin-bottom:22px}
.tab{flex:1;padding:11px;border-radius:10px;border:1px solid var(--border);background:transparent;color:var(--muted);font-size:13px;font-weight:600;transition:all .2s}
.tab.active{background:var(--blue-dim);border-color:rgba(59,130,246,.4);color:var(--blue)}

@media(max-width:640px){
  .stats-grid{grid-template-columns:1fr 1fr}
  .viz-grid{grid-template-columns:1fr}
  .form-grid-3{grid-template-columns:1fr}
  .form-grid-2{grid-template-columns:1fr}
  .header{padding:12px 16px}
  .main{padding:20px 14px}
}
</style>
</head>
<body>

<div class="header">
  <div class="logo-wrap">
    <div class="logo">⚖️</div>
    <div>
      <div class="brand">iCourtPredict</div>
      <div class="tagline">AI Court Case Scheduling & Backlog Analysis</div>
    </div>
  </div>
  <button class="btn-ghost" id="btnNew" style="display:none" onclick="newSession()">← New Session</button>
</div>

<div class="main">

  <!-- INPUT PHASE -->
  <div id="phaseInput">

    <div class="tabs">
      <button class="tab active" id="tabCSV" onclick="switchTab('csv')">📂 Upload CSV</button>
      <button class="tab" id="tabManual" onclick="switchTab('manual')">✏️ Manual Entry</button>
    </div>

    <!-- CSV -->
    <div id="panelCSV">
      <div class="card">
        <div class="card-title">Upload Court Cases CSV</div>
        <p style="font-size:13px;color:var(--muted);font-family:'DM Mono',monospace;margin-bottom:16px;line-height:1.75">
          Your CSV should have these columns (any order):<br/>
          <strong style="color:var(--text)">Case Number, Case Type, Court, Prosecutor, Date Filed, Status</strong><br/>
          Date format: <strong style="color:var(--text)">YYYY-MM-DD</strong> (e.g. 2023-04-15)
        </p>
        <div class="drop-zone" id="dropZone">
          <input type="file" accept=".csv,.txt" id="fileInput" onchange="onFileChosen(event)"/>
          <div class="drop-icon">📂</div>
          <div class="drop-title">Drop your CSV here</div>
          <div class="drop-sub">or click to browse</div>
        </div>
        <div id="filePill" style="display:none" class="file-pill">
          <span style="font-size:18px">📄</span>
          <span class="file-pill-name" id="fileName"></span>
          <button class="btn-x" onclick="clearFile()">×</button>
        </div>
        <div id="csvStatus" style="display:none"></div>
      </div>
    </div>

    <!-- Manual -->
    <div id="panelManual" style="display:none">
      <div class="card">
        <div class="card-title">Add Court Case</div>
        <div class="form-grid-3">
          <div><label>Case Number</label><input id="inCaseNum" type="text" placeholder="e.g. CR-2024-001"/></div>
          <div><label>Case Type</label>
            <select id="inCaseType">
              <option value="">Select type...</option>
              <option>Murder</option><option>Rape</option><option>Assault</option>
              <option>Fraud</option><option>Theft</option><option>Robbery</option>
              <option>Drug</option><option>Corruption</option><option>Traffic</option>
              <option>Civil</option><option>Domestic Violence</option>
            </select>
          </div>
          <div><label>Court</label><input id="inCourt" type="text" placeholder="e.g. Johannesburg Magistrate"/></div>
        </div>
        <div class="form-grid-2">
          <div><label>Prosecutor</label><input id="inProsecutor" type="text" placeholder="e.g. Adv. Smith"/></div>
          <div><label>Date Filed</label><input id="inDate" type="text" placeholder="YYYY-MM-DD"/></div>
        </div>
        <div style="margin-bottom:14px"><label>Status</label>
          <select id="inStatus">
            <option value="">Select status...</option>
            <option>Pending</option><option>Active</option><option>Postponed</option>
            <option>Awaiting Trial</option><option>In Trial</option><option>Resolved</option><option>Dismissed</option>
          </select>
        </div>
        <button class="btn-add" onclick="addCase()">+ Add Case</button>
        <div style="color:var(--red);font-size:11px;font-family:'DM Mono',monospace;margin-top:6px" id="addErr"></div>
      </div>
    </div>

    <!-- Case list preview -->
    <div class="card" id="listCard" style="display:none">
      <div class="card-title">Cases Loaded <span id="listCount" style="color:var(--blue)"></span></div>
      <div id="caseList"></div>
    </div>

    <button class="btn-gen" id="btnGen" style="display:none" onclick="generateReport()">⚖️ &nbsp;Analyse Cases &amp; Generate Report →</button>
    <div class="empty-msg" id="emptyMsg">Upload a CSV of court cases or add them manually to get started.</div>

  </div>

  <!-- DASHBOARD PHASE -->
  <div id="phaseDashboard" style="display:none">

    <!-- Stats -->
    <div class="stats-grid" id="statsGrid"></div>

    <!-- Viz -->
    <div class="viz-grid">
      <div class="viz-card">
        <div class="viz-title">Case Status Breakdown</div>
        <div class="donut-wrap">
          <svg id="donutSvg" width="150" height="150" viewBox="0 0 150 150" style="overflow:visible"></svg>
          <div class="donut-legend" id="donutLegend"></div>
        </div>
      </div>
      <div class="viz-card">
        <div class="viz-title">Waiting Time Distribution</div>
        <div id="delayBar"></div>
      </div>
    </div>

    <div class="viz-grid">
      <div class="viz-card">
        <div class="viz-title">Cases Per Court</div>
        <div id="courtBar"></div>
      </div>
      <div class="viz-card">
        <div class="viz-title">Cases Per Type</div>
        <div id="typeBar"></div>
      </div>
    </div>

    <!-- Predictions table -->
    <div class="card">
      <div class="card-title">🔮 Hearing Date Predictions &amp; Risk Analysis</div>
      <div style="overflow-x:auto">
        <table class="pred-table" id="predTable"></table>
      </div>
    </div>

    <!-- Prosecutor workload -->
    <div class="card">
      <div class="card-title">👤 Prosecutor Workload</div>
      <div id="prosecutorBar"></div>
    </div>

    <!-- AI Chat -->
    <div class="card">
      <div class="card-title">🤖 AI Legal Insights Chat</div>
      <div class="key-banner">
        <div style="font-size:13px;font-weight:700;margin-bottom:3px">🔑 Anthropic API Key <span style="font-weight:400;color:var(--muted);font-size:12px">(optional)</span></div>
        <div style="font-size:12px;color:var(--muted);font-family:'DM Mono',monospace">Get yours free at console.anthropic.com</div>
        <div class="key-row">
          <input type="password" id="apiKey" placeholder="sk-ant-..."/>
          <button class="btn-save-key" onclick="saveKey()">Save Key</button>
        </div>
        <div class="key-ok" id="keyOk" style="display:none">✓ Key saved — AI chat ready</div>
      </div>
      <div class="chips">
        <button class="chip" onclick="chip('Which court has the worst backlog and why?')">Worst backlog court?</button>
        <button class="chip" onclick="chip('Which cases are most at risk of critical delay?')">Critical risk cases</button>
        <button class="chip" onclick="chip('Which prosecutor is most overloaded?')">Overloaded prosecutor</button>
        <button class="chip" onclick="chip('Give 3 recommendations to reduce court delays.')">Reduce delays</button>
        <button class="chip" onclick="chip('Summarize the overall state of this court docket.')">Summarize docket</button>
      </div>
      <div class="chat-box" id="chatBox"></div>
      <div class="chat-row">
        <input id="chatIn" type="text" placeholder="Ask anything about this court data..." onkeydown="if(event.key==='Enter')sendChat()"/>
        <button class="btn-send" id="btnSend" onclick="sendChat()">Send</button>
      </div>
    </div>

  </div>
</div>

<script>
let cases = [];
let reportData = null;
let apiKey = '';
let chatHistory = [];

// ── Tabs ──────────────────────────────────────
function switchTab(t) {
  document.getElementById('tabCSV').classList.toggle('active', t==='csv');
  document.getElementById('tabManual').classList.toggle('active', t==='manual');
  document.getElementById('panelCSV').style.display = t==='csv' ? 'block':'none';
  document.getElementById('panelManual').style.display = t==='manual' ? 'block':'none';
}

// ── CSV Upload ────────────────────────────────
const dz = document.getElementById('dropZone');
dz.addEventListener('dragover', e=>{e.preventDefault();dz.classList.add('over');});
dz.addEventListener('dragleave', ()=>dz.classList.remove('over'));
dz.addEventListener('drop', e=>{e.preventDefault();dz.classList.remove('over');const f=e.dataTransfer.files[0];if(f)readCSV(f);});
function onFileChosen(e){if(e.target.files[0])readCSV(e.target.files[0]);}

function readCSV(f) {
  document.getElementById('fileName').textContent = f.name;
  document.getElementById('filePill').style.display = 'flex';
  setStatus('info','Reading '+f.name+'…');
  const r = new FileReader();
  r.onload = async e => {
    const res = await fetch('/parse-csv',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({csv:e.target.result})});
    const data = await res.json();
    if(data.error){setStatus('err',data.error);return;}
    if(!data.cases.length){setStatus('err','No cases found. Check your CSV columns.');return;}
    cases = data.cases;
    setStatus('ok','Loaded '+cases.length+' case'+(cases.length>1?'s':'')+' — ready to analyse!');
    renderList();
  };
  r.readAsText(f);
}

function clearFile(){
  document.getElementById('filePill').style.display='none';
  document.getElementById('fileInput').value='';
  document.getElementById('csvStatus').style.display='none';
  cases=[];renderList();
}

function setStatus(type,msg){
  const el=document.getElementById('csvStatus');
  el.style.display='flex';el.className='status-msg '+type;
  el.innerHTML='<span>'+(type==='ok'?'✓':type==='err'?'✗':'…')+'</span><span>'+esc(msg)+'</span>';
}

// ── Manual Entry ──────────────────────────────
function addCase(){
  const cn=document.getElementById('inCaseNum').value.trim();
  const ct=document.getElementById('inCaseType').value;
  const co=document.getElementById('inCourt').value.trim();
  const pr=document.getElementById('inProsecutor').value.trim();
  const dt=document.getElementById('inDate').value.trim();
  const st=document.getElementById('inStatus').value;
  const err=document.getElementById('addErr');
  if(!ct||!co||!dt){err.textContent='Case type, court and date filed are required.';return;}
  err.textContent='';
  cases.push({case_number:cn||'CASE-'+Date.now(),case_type:ct,court:co,prosecutor:pr,date_filed:dt,status:st||'Pending'});
  document.getElementById('inCaseNum').value='';
  document.getElementById('inCaseType').value='';
  document.getElementById('inCourt').value='';
  document.getElementById('inProsecutor').value='';
  document.getElementById('inDate').value='';
  document.getElementById('inStatus').value='';
  renderList();
}

// ── Case list ─────────────────────────────────
function renderList(){
  const card=document.getElementById('listCard');
  const btn=document.getElementById('btnGen');
  const empty=document.getElementById('emptyMsg');
  const count=document.getElementById('listCount');
  const list=document.getElementById('caseList');
  if(!cases.length){card.style.display='none';btn.style.display='none';empty.style.display='block';return;}
  card.style.display='block';btn.style.display='block';empty.style.display='none';
  count.textContent='('+cases.length+')';
  list.innerHTML = cases.slice(0,20).map((c,i)=>
    '<div class="c-row">'+
    '<span class="c-num">#'+(i+1)+'</span>'+
    '<span class="c-id">'+esc(c.case_number||'—')+'</span>'+
    '<span class="c-type">'+esc(c.case_type||'—')+'</span>'+
    '<span class="c-court">'+esc(c.court||'—')+'</span>'+
    '<span class="c-date">'+esc(c.date_filed||'—')+'</span>'+
    '<span style="font-size:11px;color:var(--muted);font-family:DM Mono,monospace">'+esc(c.status||'—')+'</span>'+
    '</div>'
  ).join('')+(cases.length>20?'<div style="text-align:center;padding:10px;color:var(--muted);font-size:12px;font-family:DM Mono,monospace">…and '+(cases.length-20)+' more</div>':'');
}

// ── Generate Report ───────────────────────────
async function generateReport(){
  const res = await fetch('/analyse',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({cases})});
  reportData = await res.json();
  chatHistory=[];
  renderDashboard(reportData);
}

// ── Dashboard ─────────────────────────────────
function renderDashboard(d){
  document.getElementById('phaseInput').style.display = 'none';
  document.getElementById('phaseDashboard').style.display= 'block';
  document.getElementById('btnNew').style.display = 'block';

  // Stats
  document.getElementById('statsGrid').innerHTML =
    sc('Total Cases', d.total, 'rgba(59,130,246,.25)', 'var(--blue)') +
    sc('Avg Wait', d.avg_delay+' days', 'rgba(245,158,11,.2)', 'var(--amber)') +
    sc('Backlog (6m+)', d.backlog, 'rgba(249,115,22,.2)', '#f97316') +
    sc('Critical (1y+)', d.critical, 'rgba(239,68,68,.2)', 'var(--red)');

  // Donut — status
  renderDonut(d.status_counts);

  // Bar charts
  renderBarChart('delayBar', d.delay_buckets, ['#22c55e','#86efac','#f59e0b','#f97316','#ef4444']);
  renderBarChart('courtBar', d.court_counts, ['#3b82f6']);
  renderBarChart('typeBar', d.type_counts, ['#a78bfa']);
  renderBarChart('prosecutorBar', d.prosecutor_counts, ['#06b6d4']);

  // Predictions table
  const head = '<tr><th>Case #</th><th>Type</th><th>Court</th><th>Waiting</th><th>Predicted Hearing</th><th>Risk</th></tr>';
  const rows = d.predictions.map(p=>
    '<tr>'+
    '<td style="color:var(--blue)">'+esc(p.case_number||'—')+'</td>'+
    '<td>'+esc(p.case_type||'—')+'</td>'+
    '<td style="color:var(--muted)">'+esc(p.court||'—')+'</td>'+
    '<td>'+esc(p.days_waiting)+' days</td>'+
    '<td>'+esc(p.predicted_hearing)+'</td>'+
    '<td><span class="risk '+esc(p.risk)+'">'+esc(p.risk)+'</span></td>'+
    '</tr>'
  ).join('');
  document.getElementById('predTable').innerHTML = head+rows;

  document.getElementById('chatBox').innerHTML='';
}

// ── Donut ─────────────────────────────────────
function renderDonut(counts){
  const palette=['#3b82f6','#22c55e','#f59e0b','#ef4444','#a78bfa','#06b6d4','#f97316'];
  const entries = Object.entries(counts);
  const total = entries.reduce((s,[,v])=>s+v,0);
  const cx=75,cy=75,r=58,inner=38;
  let angle=-Math.PI/2, paths='', i=0;
  entries.forEach(([label,count])=>{
    const sweep=(count/total)*2*Math.PI;
    const x1=cx+r*Math.cos(angle),y1=cy+r*Math.sin(angle);
    const x2=cx+r*Math.cos(angle+sweep),y2=cy+r*Math.sin(angle+sweep);
    const ix1=cx+inner*Math.cos(angle),iy1=cy+inner*Math.sin(angle);
    const ix2=cx+inner*Math.cos(angle+sweep),iy2=cy+inner*Math.sin(angle+sweep);
    const large=sweep>Math.PI?1:0;
    const col=palette[i%palette.length];
    paths+='<path d="M'+ix1+' '+iy1+' L'+x1+' '+y1+' A'+r+' '+r+' 0 '+large+' 1 '+x2+' '+y2+' L'+ix2+' '+iy2+' A'+inner+' '+inner+' 0 '+large+' 0 '+ix1+' '+iy1+' Z" fill="'+col+'" opacity=".9"/>';
    angle+=sweep;i++;
  });
  paths+='<text x="75" y="71" text-anchor="middle" font-family="Space Mono,monospace" font-size="20" font-weight="700" fill="#e8edf4">'+total+'</text>';
  paths+='<text x="75" y="85" text-anchor="middle" font-family="DM Mono,monospace" font-size="9" fill="#5a7a9a">CASES</text>';
  document.getElementById('donutSvg').innerHTML=paths;
  i=0;
  document.getElementById('donutLegend').innerHTML=entries.map(([label,count])=>{
    const col=palette[i++%palette.length];
    return '<div class="donut-item"><span class="donut-swatch" style="background:'+col+'"></span><span class="donut-label">'+esc(label)+'</span><span style="font-weight:700;color:'+col+'">'+count+'</span><span style="color:var(--muted);font-size:11px"> '+Math.round(count/total*100)+'%</span></div>';
  }).join('');
}

// ── Generic bar chart ─────────────────────────
function renderBarChart(elId,data,colors){
  const entries=Object.entries(data);
  const maxVal=Math.max(...entries.map(([,v])=>v),1);
  const el=document.getElementById(elId);
  if(!el)return;
  el.innerHTML=entries.map(([k,v],i)=>{
    const col=colors[i%colors.length]||'#3b82f6';
    const pct=Math.round(v/maxVal*100);
    return '<div class="bc-row"><span class="bc-label">'+esc(k)+'</span><div class="bc-track"><div class="bc-fill" style="width:'+pct+'%;background:'+col+'">'+(v>0?'<span class="bc-num">'+v+'</span>':'')+'</div></div></div>';
  }).join('');
}

// ── AI Chat ───────────────────────────────────
function saveKey(){
  const v=document.getElementById('apiKey').value.trim();
  if(!v.startsWith('sk-')){alert('Key should start with sk-ant-');return;}
  apiKey=v;document.getElementById('keyOk').style.display='flex';document.getElementById('apiKey').value='';
}
function chip(q){document.getElementById('chatIn').value=q;sendChat();}

function ctx(){
  if(!reportData)return'';
  const d=reportData;
  return 'Court data: total='+d.total+', avg_wait='+d.avg_delay+' days, backlog_6m='+d.backlog+', critical_1y='+d.critical+
    ', courts='+JSON.stringify(d.court_counts)+', types='+JSON.stringify(d.type_counts)+
    ', prosecutors='+JSON.stringify(d.prosecutor_counts)+', statuses='+JSON.stringify(d.status_counts)+'.';
}

async function sendChat(){
  const inp=document.getElementById('chatIn');const q=inp.value.trim();
  if(!q)return;
  if(!apiKey){addMsg('error','Save your API key above first.');return;}
  addMsg('user',q);inp.value='';document.getElementById('btnSend').disabled=true;
  const tid=addTyping();
  try{
    const res=await fetch('https://api.anthropic.com/v1/messages',{
      method:'POST',
      headers:{'Content-Type':'application/json','x-api-key':apiKey,'anthropic-version':'2023-06-01','anthropic-dangerous-direct-browser-access':'true'},
      body:JSON.stringify({model:'claude-opus-4-6',max_tokens:600,
        system:'You are a legal analytics AI assistant helping analyse court case data and judicial backlogs. Be concise and specific. '+ctx(),
        messages:[...chatHistory,{role:'user',content:q}]})
    });
    rmTyping(tid);
    if(!res.ok){const e=await res.json();addMsg('error','API error: '+(e.error?.message||res.status));}
    else{
      const data=await res.json();const reply=data.content[0].text.trim();
      chatHistory.push({role:'user',content:q},{role:'assistant',content:reply});
      addMsg('ai',reply);
    }
  }catch(e){rmTyping(tid);addMsg('error','Error: '+e.message);}
  document.getElementById('btnSend').disabled=false;
}

function addMsg(type,text){const box=document.getElementById('chatBox');const d=document.createElement('div');d.className='chat-msg '+type;d.textContent=text;box.appendChild(d);box.scrollTop=box.scrollHeight;}
function addTyping(){const box=document.getElementById('chatBox');const d=document.createElement('div');const id='ty'+Date.now();d.id=id;d.className='chat-msg ai typing';d.innerHTML='<span></span><span></span><span></span>';box.appendChild(d);box.scrollTop=box.scrollHeight;return id;}
function rmTyping(id){const e=document.getElementById(id);if(e)e.remove();}

// ── Reset ─────────────────────────────────────
function newSession(){
  cases=[];reportData=null;chatHistory=[];
  document.getElementById('phaseInput').style.display ='block';
  document.getElementById('phaseDashboard').style.display='none';
  document.getElementById('btnNew').style.display ='none';
  document.getElementById('fileInput').value='';
  document.getElementById('filePill').style.display='none';
  document.getElementById('csvStatus').style.display='none';
  renderList();switchTab('csv');
}

function sc(label,val,border,color){
  return '<div class="stat-card" style="border:1px solid '+(border||'var(--border)')+'">'+
    '<div class="stat-label">'+label+'</div>'+
    '<div class="stat-value" style="color:'+(color||'var(--text)')+'">'+val+'</div></div>';
}
function esc(s){return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');}
</script>
</body>
</html>"""


# =========================================
# HTTP SERVER
# =========================================

class Handler(http.server.BaseHTTPRequestHandler):

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(HTML.encode())

    def do_POST(self):
        path = urlparse(self.path).path
        length = int(self.headers.get("Content-Length", 0))
        payload = json.loads(self.rfile.read(length))

        if path == "/analyse":
            self._json(analyse_cases(payload.get("cases", [])))

        elif path == "/parse-csv":
            try:
                cases = parse_csv(payload.get("csv", ""))
                self._json({"cases": cases})
            except Exception as e:
                self._json({"error": str(e), "cases": []})

        else:
            self.send_response(404)
            self.end_headers()

    def _json(self, data):
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    PORT = 5050
    server = http.server.HTTPServer(("localhost", PORT), Handler)

    print("╔═══════════════════════════════════════════╗")
    print("║ iCourtPredict ║")
    print("║ AI Court Case Scheduling & Analytics ║")
    print(f"║ http://localhost:{PORT} ║")
    print("║ ║")
    print("║ No pip installs needed! ║")
    print("║ Press Ctrl+C to stop ║")
    print("╚═══════════════════════════════════════════╝")

    threading.Timer(0.9, lambda: webbrowser.open(f"http://localhost:{PORT}")).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")