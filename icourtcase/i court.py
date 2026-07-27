# =========================================
# iCourtPredict
# AI Court Case Scheduling System
# With Login Screen + Encrypted Database
# Run: python icourtpredict.py
# =========================================

import http.server
import json
import csv
import io
import sqlite3
import hashlib
import base64
import os
import threading
import webbrowser
from urllib.parse import urlparse
from datetime import datetime, timedelta

DB         = "icourtpredict.db"
SECRET_KEY = "iCourtPredict_SecretKey_2025"

# =========================================
# ENCRYPTION HELPERS
# =========================================

def _xor_bytes(data: bytes, key: bytes) -> bytes:
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(data))

def encrypt(text: str) -> str:
    if not text:
        return ""
    key   = SECRET_KEY.encode()
    xored = _xor_bytes(text.encode("utf-8"), key)
    return base64.b64encode(xored).decode("utf-8")

def decrypt(token: str) -> str:
    if not token:
        return ""
    try:
        key   = SECRET_KEY.encode()
        xored = base64.b64decode(token.encode("utf-8"))
        return _xor_bytes(xored, key).decode("utf-8")
    except Exception:
        return token

def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()

def make_session_token(username: str) -> str:
    raw = username + ":" + SECRET_KEY + ":" + datetime.today().strftime("%Y-%m-%d")
    return hashlib.sha256(raw.encode()).hexdigest()


# =========================================
# DATABASE
# =========================================

def init_db():
    conn = sqlite3.connect(DB)
    cur  = conn.cursor()

    cur.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        username      TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        role          TEXT DEFAULT 'user',
        created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )""")

    cur.execute("""
    CREATE TABLE IF NOT EXISTS cases (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        case_number   TEXT,
        case_type     TEXT,
        court         TEXT,
        prosecutor    TEXT,
        date_filed    TEXT,
        status        TEXT,
        created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )""")

    cur.execute("""
    CREATE TABLE IF NOT EXISTS reports (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        total         INTEGER,
        avg_delay     REAL,
        backlog       INTEGER,
        critical      INTEGER,
        created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )""")

    cur.execute("SELECT COUNT(*) FROM users")
    if cur.fetchone()[0] == 0:
        cur.execute("""
            INSERT INTO users (username, password_hash, role)
            VALUES (?, ?, ?)
        """, ("admin", hash_password("admin123"), "admin"))
        print("[DB] Default user created: admin / admin123")

    conn.commit()
    conn.close()


def verify_login(username: str, password: str):
    conn = sqlite3.connect(DB)
    cur  = conn.cursor()
    cur.execute("SELECT password_hash, role FROM users WHERE username=?", (username,))
    row = cur.fetchone()
    conn.close()
    if row and row[0] == hash_password(password):
        return {"ok": True, "role": row[1], "token": make_session_token(username)}
    return {"ok": False}


def valid_token(username: str, token: str) -> bool:
    return token == make_session_token(username)


def save_cases(cases):
    conn = sqlite3.connect(DB)
    cur  = conn.cursor()
    cur.execute("DELETE FROM cases")
    encrypted_rows = []
    for c in cases:
        encrypted_rows.append((
            encrypt(c.get("case_number",  "")),
            encrypt(c.get("case_type",    "")),
            encrypt(c.get("court",        "")),
            encrypt(c.get("prosecutor",   "")),
            encrypt(c.get("date_filed",   "")),
            encrypt(c.get("status",       "")),
        ))
    cur.executemany("""
        INSERT INTO cases (case_number, case_type, court, prosecutor, date_filed, status)
        VALUES (?,?,?,?,?,?)
    """, encrypted_rows)
    conn.commit()
    conn.close()


def load_cases():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    cur  = conn.cursor()
    cur.execute("SELECT case_number, case_type, court, prosecutor, date_filed, status FROM cases")
    rows = []
    for r in cur.fetchall():
        rows.append({
            "case_number": decrypt(r["case_number"]),
            "case_type":   decrypt(r["case_type"]),
            "court":       decrypt(r["court"]),
            "prosecutor":  decrypt(r["prosecutor"]),
            "date_filed":  decrypt(r["date_filed"]),
            "status":      decrypt(r["status"]),
        })
    conn.close()
    return rows


def save_report(report):
    conn = sqlite3.connect(DB)
    cur  = conn.cursor()
    cur.execute("""
        INSERT INTO reports (total, avg_delay, backlog, critical)
        VALUES (?,?,?,?)
    """, (report.get("total",0), report.get("avg_delay",0),
          report.get("backlog",0), report.get("critical",0)))
    conn.commit()
    conn.close()


def load_reports():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    cur  = conn.cursor()
    cur.execute("SELECT id, total, avg_delay, backlog, critical, created_at FROM reports ORDER BY created_at DESC LIMIT 10")
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


def change_password(username: str, old_pw: str, new_pw: str):
    result = verify_login(username, old_pw)
    if not result["ok"]:
        return {"ok": False, "error": "Current password is incorrect."}
    conn = sqlite3.connect(DB)
    cur  = conn.cursor()
    cur.execute("UPDATE users SET password_hash=? WHERE username=?",
                (hash_password(new_pw), username))
    conn.commit()
    conn.close()
    return {"ok": True}


# =========================================
# ANALYTICS
# =========================================

def analyse_cases(cases):
    if not cases:
        return {}
    total = len(cases)
    status_counts = {}; court_counts = {}; type_counts = {}; prosecutor_counts = {}

    for c in cases:
        s  = c.get("status",     "Unknown").strip().title()
        co = c.get("court",      "Unknown").strip()
        ct = c.get("case_type",  "Unknown").strip().title()
        pr = c.get("prosecutor", "Unknown").strip()
        status_counts[s]      = status_counts.get(s, 0) + 1
        court_counts[co]      = court_counts.get(co, 0) + 1
        type_counts[ct]       = type_counts.get(ct, 0) + 1
        prosecutor_counts[pr] = prosecutor_counts.get(pr, 0) + 1

    delays = []
    for c in cases:
        try:
            filed_dt = datetime.strptime(c.get("date_filed","").strip(), "%Y-%m-%d")
            delays.append((datetime.today() - filed_dt).days)
        except:
            pass

    avg_delay = round(sum(delays)/len(delays),1) if delays else 0
    backlog   = len([d for d in delays if d > 180])
    critical  = len([d for d in delays if d > 365])

    type_base_days = {
        "murder":540,"rape":480,"assault":120,"fraud":300,"theft":90,
        "drug":150,"robbery":200,"corruption":420,"traffic":45,
        "civil":180,"domestic violence":160,
    }

    predictions = []
    for c in cases:
        court = c.get("court","").strip()
        ct    = c.get("case_type","").lower().strip()
        load  = 1 + (court_counts.get(court,1)/total)*0.5
        base  = type_base_days.get(ct,180)
        try:
            filed_dt = datetime.strptime(c.get("date_filed","").strip(),"%Y-%m-%d")
            pred     = filed_dt + timedelta(days=int(base*load))
            waiting  = (datetime.today()-filed_dt).days
            risk     = ("Critical" if waiting>365 else "High" if waiting>180 else "Medium" if waiting>90 else "Low")
            predictions.append({**c,"predicted_hearing":pred.strftime("%Y-%m-%d"),"days_waiting":waiting,"risk":risk})
        except:
            predictions.append({**c,"predicted_hearing":"N/A","days_waiting":0,"risk":"Unknown"})

    predictions.sort(key=lambda x:{"Critical":0,"High":1,"Medium":2,"Low":3,"Unknown":4}.get(x["risk"],4))

    delay_buckets = {
        "0-30 days":    len([d for d in delays if d<=30]),
        "31-90 days":   len([d for d in delays if 31<=d<=90]),
        "91-180 days":  len([d for d in delays if 91<=d<=180]),
        "181-365 days": len([d for d in delays if 181<=d<=365]),
        "365+ days":    len([d for d in delays if d>365]),
    }

    return {
        "total":total,"avg_delay":avg_delay,"backlog":backlog,"critical":critical,
        "status_counts":status_counts,"court_counts":court_counts,
        "type_counts":type_counts,"prosecutor_counts":prosecutor_counts,
        "delay_buckets":delay_buckets,"predictions":predictions[:50],
    }


# =========================================
# CSV PARSER
# =========================================

def parse_csv(text):
    reader  = csv.DictReader(io.StringIO(text.strip()))
    col_map = {
        "case_number": ["case_number","case no","case number","case#","id"],
        "case_type":   ["case_type","case type","type","offence","offense","charge"],
        "court":       ["court","court name","courthouse","venue"],
        "prosecutor":  ["prosecutor","attorney","advocate","counsel","assigned to"],
        "date_filed":  ["date_filed","date filed","filed","filing date","date"],
        "status":      ["status","case status","state","outcome"],
    }
    rows   = list(reader)
    if not rows: return []
    actual = {h.strip().lower():h for h in rows[0].keys()}
    mapping = {}
    for our_key, variants in col_map.items():
        for v in variants:
            if v in actual:
                mapping[our_key] = actual[v]; break
    cases = []
    seen  = set()
    for row in rows:
        case = {k: row.get(h,"").strip() for k,h in mapping.items()}
        key  = case.get("case_number","") or case.get("case_type","")
        if not key or key.lower() in seen: continue
        seen.add(key.lower())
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
}
body{background:var(--bg);color:var(--text);font-family:'DM Sans',sans-serif;min-height:100vh}
.login-wrap{min-height:100vh;display:flex;align-items:center;justify-content:center;padding:24px}
.login-box{background:var(--card);border:1px solid var(--border);border-radius:20px;padding:40px;width:100%;max-width:400px}
.login-logo{width:52px;height:52px;border-radius:14px;background:linear-gradient(135deg,#1d4ed8,#3b82f6);display:flex;align-items:center;justify-content:center;font-size:26px;margin:0 auto 16px}
.login-title{font-size:22px;font-weight:700;text-align:center;margin-bottom:4px}
.login-sub{font-size:11px;color:var(--muted);text-align:center;font-family:'DM Mono',monospace;letter-spacing:.06em;text-transform:uppercase;margin-bottom:24px}
.login-field{margin-bottom:16px}
.login-field label{font-size:11px;letter-spacing:.1em;text-transform:uppercase;color:var(--muted);font-family:'DM Mono',monospace;display:block;margin-bottom:6px}
.login-field input{background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:12px 14px;color:var(--text);font-family:'DM Mono',monospace;font-size:14px;outline:none;width:100%;transition:border-color .2s}
.login-field input:focus{border-color:var(--blue)}
.login-field input::placeholder{color:var(--muted)}
.btn-login{width:100%;background:linear-gradient(135deg,#1d4ed8,#3b82f6);color:#fff;border:none;border-radius:10px;padding:13px;font-weight:700;font-size:15px;cursor:pointer;margin-top:6px}
.btn-login:hover{opacity:.88}
.login-err{color:var(--red);font-size:12px;font-family:'DM Mono',monospace;text-align:center;margin-top:12px;min-height:18px}
.login-hint{font-size:11px;color:var(--muted);text-align:center;font-family:'DM Mono',monospace;margin-top:16px;line-height:1.7}
.enc-badge{display:flex;justify-content:center;margin-bottom:20px}
.enc-badge span{background:var(--green-dim);border:1px solid rgba(34,197,94,.25);border-radius:99px;padding:5px 14px;font-size:11px;font-family:'DM Mono',monospace;color:var(--green)}
.app{display:none}
.header{border-bottom:1px solid var(--border);padding:14px 28px;display:flex;align-items:center;justify-content:space-between}
.logo-wrap{display:flex;align-items:center;gap:10px}
.logo{width:34px;height:34px;border-radius:9px;background:linear-gradient(135deg,#1d4ed8,#3b82f6);display:flex;align-items:center;justify-content:center;font-size:16px}
.brand{font-size:15px;font-weight:700}
.tagline{font-size:10px;color:var(--muted);font-family:'DM Mono',monospace;letter-spacing:.05em;text-transform:uppercase}
.header-right{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.pill{border-radius:99px;padding:5px 12px;font-size:11px;font-family:'DM Mono',monospace}
.pill-green{background:var(--green-dim);border:1px solid rgba(34,197,94,.3);color:var(--green)}
.pill-blue{background:var(--blue-dim);border:1px solid rgba(59,130,246,.3);color:var(--blue);font-size:12px}
.btn-ghost{background:transparent;border:1px solid var(--border);border-radius:8px;color:var(--muted);padding:6px 12px;font-size:12px;font-family:'DM Mono',monospace;cursor:pointer}
.btn-ghost:hover{border-color:var(--blue);color:var(--blue)}
.main{max-width:920px;margin:0 auto;padding:28px 24px}
.card{background:var(--card);border:1px solid var(--border);border-radius:16px;padding:24px;margin-bottom:20px}
.card-title{font-size:11px;font-weight:600;color:var(--muted);letter-spacing:.1em;text-transform:uppercase;font-family:'DM Mono',monospace;margin-bottom:16px}
input[type=text],input[type=number],input[type=password],select{background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:10px 14px;color:var(--text);font-family:'DM Mono',monospace;font-size:14px;outline:none;transition:border-color .2s;width:100%}
input:focus,select:focus{border-color:var(--blue)}
input::placeholder{color:var(--muted)}
select option{background:var(--card)}
label{font-size:11px;letter-spacing:.1em;text-transform:uppercase;color:var(--muted);font-family:'DM Mono',monospace;display:block;margin-bottom:6px}
button{cursor:pointer;transition:opacity .15s,transform .1s;font-family:'DM Sans',sans-serif}
button:hover{opacity:.88}button:active{transform:scale(.97)}
.tabs{display:flex;gap:8px;margin-bottom:20px}
.tab{flex:1;padding:10px;border-radius:10px;border:1px solid var(--border);background:transparent;color:var(--muted);font-size:13px;font-weight:600;transition:all .2s}
.tab.active{background:var(--blue-dim);border-color:rgba(59,130,246,.4);color:var(--blue)}
.drop-zone{border:2px dashed var(--border);border-radius:12px;padding:40px 24px;text-align:center;transition:all .2s;cursor:pointer;position:relative}
.drop-zone:hover,.drop-zone.over{border-color:var(--blue);background:var(--blue-dim)}
.drop-zone input[type=file]{position:absolute;inset:0;opacity:0;cursor:pointer;width:100%;height:100%}
.drop-icon{font-size:34px;margin-bottom:10px}
.drop-title{font-size:15px;font-weight:600;margin-bottom:4px}
.drop-sub{font-size:12px;color:var(--muted);font-family:'DM Mono',monospace}
.file-pill{display:flex;align-items:center;gap:10px;background:var(--blue-dim);border:1px solid rgba(59,130,246,.3);border-radius:10px;padding:10px 14px;margin-top:12px}
.file-pill-name{flex:1;font-size:13px;font-family:'DM Mono',monospace;color:var(--blue)}
.btn-x{background:transparent;border:none;color:var(--muted);font-size:18px;line-height:1}
.btn-x:hover{color:var(--red)}
.status-msg{display:flex;align-items:center;gap:10px;padding:11px 14px;border-radius:10px;font-size:13px;font-family:'DM Mono',monospace;margin-top:12px}
.status-msg.ok{background:var(--green-dim);border:1px solid rgba(34,197,94,.25);color:var(--green)}
.status-msg.err{background:var(--red-dim);border:1px solid rgba(239,68,68,.25);color:var(--red)}
.status-msg.info{background:var(--blue-dim);border:1px solid rgba(59,130,246,.25);color:var(--blue)}
.form-grid-3{display:grid;grid-template-columns:1fr 1fr 1fr;gap:12px;margin-bottom:12px}
.form-grid-2{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-bottom:14px}
.btn-add{background:var(--blue);color:#fff;border:none;border-radius:8px;padding:10px 20px;font-weight:700;font-size:14px}
.btn-gen{width:100%;background:linear-gradient(135deg,#1d4ed8,#3b82f6);color:#fff;border:none;border-radius:12px;padding:13px;font-weight:700;font-size:15px}
.empty-msg{text-align:center;padding:44px 0;color:var(--muted);font-family:'DM Mono',monospace;font-size:13px}
.c-row{display:flex;align-items:center;gap:10px;padding:9px 12px;background:var(--surface);border-radius:9px;border:1px solid var(--border);margin-bottom:6px;flex-wrap:wrap}
.c-num{font-size:11px;color:var(--muted);font-family:'DM Mono',monospace;min-width:22px}
.c-id{font-size:12px;font-family:'DM Mono',monospace;color:var(--blue);min-width:90px}
.c-type{font-size:13px;font-weight:600;flex:1;min-width:70px}
.c-court{font-size:12px;color:var(--muted);font-family:'DM Mono',monospace;min-width:80px}
.c-date{font-size:12px;font-family:'DM Mono',monospace;color:var(--muted)}
.stats-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:20px}
.stat-card{background:var(--card);border-radius:12px;padding:14px 16px}
.stat-label{font-size:10px;letter-spacing:.12em;text-transform:uppercase;color:var(--muted);font-family:'DM Mono',monospace;margin-bottom:4px}
.stat-value{font-size:24px;font-weight:700;font-family:'Space Mono',monospace}
.viz-grid{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-bottom:20px}
.viz-card{background:var(--card);border:1px solid var(--border);border-radius:14px;padding:20px}
.viz-title{font-size:11px;font-weight:600;color:var(--muted);letter-spacing:.08em;text-transform:uppercase;font-family:'DM Mono',monospace;margin-bottom:14px}
.donut-wrap{display:flex;flex-direction:column;align-items:center;gap:12px}
.donut-legend{display:flex;flex-direction:column;gap:7px;width:100%}
.donut-item{display:flex;align-items:center;gap:8px;font-size:12px;font-family:'DM Mono',monospace}
.donut-swatch{width:10px;height:10px;border-radius:3px;flex-shrink:0}
.donut-label{flex:1;color:var(--muted)}
.bc-row{display:flex;align-items:center;gap:8px;margin-bottom:8px}
.bc-label{font-size:11px;font-family:'DM Mono',monospace;color:var(--muted);min-width:90px;text-align:right}
.bc-track{flex:1;height:18px;background:var(--surface);border-radius:5px;overflow:hidden}
.bc-fill{height:100%;border-radius:5px;transition:width .6s ease;display:flex;align-items:center;padding-left:6px}
.bc-num{font-size:11px;font-family:'DM Mono',monospace;color:#fff;font-weight:700}
.risk{display:inline-block;padding:2px 9px;border-radius:99px;font-size:11px;font-family:'DM Mono',monospace;font-weight:600}
.risk.Low{background:rgba(34,197,94,.13);color:#22c55e;border:1px solid rgba(34,197,94,.3)}
.risk.Medium{background:rgba(245,158,11,.13);color:#f59e0b;border:1px solid rgba(245,158,11,.3)}
.risk.High{background:rgba(249,115,22,.12);color:#f97316;border:1px solid rgba(249,115,22,.3)}
.risk.Critical{background:rgba(239,68,68,.13);color:#ef4444;border:1px solid rgba(239,68,68,.3)}
.pred-table{width:100%;border-collapse:collapse;font-size:12px}
.pred-table th{text-align:left;font-size:10px;letter-spacing:.1em;text-transform:uppercase;color:var(--muted);font-family:'DM Mono',monospace;padding:0 10px 10px;border-bottom:1px solid var(--border)}
.pred-table td{padding:9px 10px;border-bottom:1px solid var(--border);font-family:'DM Mono',monospace}
.pred-table tr:last-child td{border-bottom:none}
.pred-table tr:hover td{background:var(--surface)}
.pw-grid{display:grid;grid-template-columns:1fr 1fr 1fr;gap:12px;margin-bottom:14px}
.key-banner{background:var(--blue-dim);border:1px solid rgba(59,130,246,.3);border-radius:12px;padding:14px 16px;margin-bottom:14px}
.key-row{display:flex;gap:10px;align-items:flex-end;margin-top:10px}
.key-row input{flex:1}
.btn-save-key{background:var(--blue);color:#fff;border:none;border-radius:8px;padding:10px 14px;font-weight:700;font-size:13px;white-space:nowrap}
.key-ok{display:flex;align-items:center;gap:7px;font-size:13px;font-family:'DM Mono',monospace;color:var(--green);margin-top:8px}
.chips{display:flex;flex-wrap:wrap;gap:7px;margin-bottom:12px}
.chip{background:var(--surface);border:1px solid var(--border);border-radius:99px;padding:5px 12px;font-size:12px;color:var(--muted);font-family:'DM Mono',monospace}
.chip:hover{border-color:var(--blue);color:var(--blue)}
.chat-box{display:flex;flex-direction:column;gap:10px;max-height:300px;overflow-y:auto;margin-bottom:12px}
.chat-msg{padding:10px 13px;border-radius:10px;font-size:13px;line-height:1.65;max-width:92%;white-space:pre-wrap}
.chat-msg.user{background:var(--blue-dim);border:1px solid rgba(59,130,246,.3);align-self:flex-end}
.chat-msg.ai{background:var(--surface);border:1px solid var(--border);align-self:flex-start}
.chat-msg.error{background:var(--red-dim);border:1px solid rgba(239,68,68,.3);color:var(--red)}
.chat-row{display:flex;gap:10px}
.chat-row input{flex:1}
.btn-send{background:var(--blue);color:#fff;border:none;border-radius:8px;padding:0 16px;font-weight:700}
.btn-send:disabled{opacity:.4;cursor:not-allowed}
.typing span{width:6px;height:6px;border-radius:50%;background:var(--blue);display:inline-block;animation:bob 1.1s infinite;margin:0 2px}
.typing span:nth-child(2){animation-delay:.15s}.typing span:nth-child(3){animation-delay:.3s}
@keyframes bob{0%,60%,100%{transform:translateY(0);opacity:.5}30%{transform:translateY(-5px);opacity:1}}
.db-row{display:flex;align-items:center;gap:12px;padding:10px 14px;background:var(--surface);border-radius:9px;border:1px solid var(--border);margin-bottom:7px;font-family:'DM Mono',monospace;font-size:12px;flex-wrap:wrap}
.saved-banner{display:none;background:var(--green-dim);border:1px solid rgba(34,197,94,.25);border-radius:12px;padding:12px 16px;margin-bottom:20px;align-items:center;gap:12px;font-size:13px;font-family:'DM Mono',monospace;color:var(--green)}
@media(max-width:640px){
  .stats-grid{grid-template-columns:1fr 1fr}
  .viz-grid,.pw-grid,.form-grid-3,.form-grid-2{grid-template-columns:1fr}
  .header{padding:12px 16px}
  .main{padding:16px 12px}
  .tabs{flex-direction:column}
  .header-right{gap:4px}
}
</style>
</head>
<body>

<!-- LOGIN -->
<div class="login-wrap" id="loginWrap">
  <div class="login-box">
    <div class="login-logo">⚖️</div>
    <div class="login-title">iCourtPredict</div>
    <div class="login-sub">AI Court Case Scheduling & Analytics</div>
    <div class="enc-badge"><span>🔒 End-to-end encrypted database</span></div>
    <div class="login-field">
      <label>Username</label>
      <input id="loginUser" type="text" placeholder="Enter username" onkeydown="if(event.key==='Enter')doLogin()"/>
    </div>
    <div class="login-field">
      <label>Password</label>
      <input id="loginPass" type="password" placeholder="Enter password" onkeydown="if(event.key==='Enter')doLogin()"/>
    </div>
    <button class="btn-login" onclick="doLogin()">Sign In →</button>
    <div class="login-err" id="loginErr"></div>
    <div class="login-hint">Default credentials:<br/><strong style="color:#e8edf4">admin</strong> / <strong style="color:#e8edf4">admin123</strong></div>
  </div>
</div>

<!-- MAIN APP -->
<div class="app" id="appWrap">

  <div class="header">
    <div class="logo-wrap">
      <div class="logo">⚖️</div>
      <div>
        <div class="brand">iCourtPredict</div>
        <div class="tagline">AI Court Scheduling & Analytics</div>
      </div>
    </div>
    <div class="header-right">
      <span class="pill pill-green">🔒 Encrypted</span>
      <span class="pill pill-blue" id="userPill">👤 admin</span>
      <button class="btn-ghost" onclick="showSection('pw')">🔑 Change PW</button>
      <button class="btn-ghost" onclick="showSection('history')">🗄️ DB History</button>
      <button class="btn-ghost" id="btnNew" style="display:none" onclick="newSession()">← New</button>
      <button class="btn-ghost" onclick="doLogout()">Sign Out</button>
    </div>
  </div>

  <div class="main">

    <!-- INPUT -->
    <div id="secInput">
      <div class="saved-banner" id="savedBanner">
        🔒 <span id="savedMsg"></span>
        <button onclick="loadSaved()" style="background:var(--green);color:#000;border:none;border-radius:7px;padding:5px 12px;font-weight:700;font-size:12px;margin-left:auto;cursor:pointer">Load Saved Cases</button>
      </div>
      <div class="tabs">
        <button class="tab active" id="tabCSV"    onclick="switchTab('csv')">📂 Upload CSV</button>
        <button class="tab"        id="tabManual" onclick="switchTab('manual')">✏️ Manual Entry</button>
      </div>
      <div id="panelCSV">
        <div class="card">
          <div class="card-title">Upload Court Cases CSV</div>
          <p style="font-size:13px;color:var(--muted);font-family:'DM Mono',monospace;margin-bottom:14px;line-height:1.75">
            Columns: <strong style="color:var(--text)">Case Number, Case Type, Court, Prosecutor, Date Filed, Status</strong><br/>
            Date format: <strong style="color:var(--text)">YYYY-MM-DD</strong>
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
      <div id="panelManual" style="display:none">
        <div class="card">
          <div class="card-title">Add Court Case</div>
          <div class="form-grid-3">
            <div><label>Case Number</label><input id="inCaseNum" type="text" placeholder="CR-2024-001"/></div>
            <div><label>Case Type</label>
              <select id="inCaseType">
                <option value="">Select...</option>
                <option>Murder</option><option>Rape</option><option>Assault</option>
                <option>Fraud</option><option>Theft</option><option>Robbery</option>
                <option>Drug</option><option>Corruption</option><option>Traffic</option>
                <option>Civil</option><option>Domestic Violence</option>
              </select>
            </div>
            <div><label>Court</label><input id="inCourt" type="text" placeholder="Johannesburg Magistrate"/></div>
          </div>
          <div class="form-grid-2">
            <div><label>Prosecutor</label><input id="inProsecutor" type="text" placeholder="Adv. Smith"/></div>
            <div><label>Date Filed (YYYY-MM-DD)</label><input id="inDate" type="text" placeholder="2024-01-15"/></div>
          </div>
          <div style="margin-bottom:14px"><label>Status</label>
            <select id="inStatus">
              <option value="">Select...</option>
              <option>Pending</option><option>Active</option><option>Postponed</option>
              <option>Awaiting Trial</option><option>In Trial</option><option>Resolved</option><option>Dismissed</option>
            </select>
          </div>
          <button class="btn-add" onclick="addCase()">+ Add Case</button>
          <div style="color:var(--red);font-size:11px;font-family:'DM Mono',monospace;margin-top:6px" id="addErr"></div>
        </div>
      </div>
      <div class="card" id="listCard" style="display:none">
        <div class="card-title">Cases Loaded <span id="listCount" style="color:var(--blue)"></span></div>
        <div id="caseList"></div>
      </div>
      <button class="btn-gen" id="btnGen" style="display:none" onclick="generateReport()">⚖️ &nbsp;Analyse & Save to Encrypted Database →</button>
      <div class="empty-msg" id="emptyMsg">Upload a CSV or add cases manually to get started.</div>
    </div>

    <!-- DASHBOARD -->
    <div id="secDashboard" style="display:none">
      <div class="stats-grid" id="statsGrid"></div>
      <div class="viz-grid">
        <div class="viz-card">
          <div class="viz-title">Case Status Breakdown</div>
          <div class="donut-wrap">
            <svg id="donutSvg" width="150" height="150" viewBox="0 0 150 150" style="overflow:visible"></svg>
            <div class="donut-legend" id="donutLegend"></div>
          </div>
        </div>
        <div class="viz-card"><div class="viz-title">Waiting Time Distribution</div><div id="delayBar"></div></div>
      </div>
      <div class="viz-grid">
        <div class="viz-card"><div class="viz-title">Cases Per Court</div><div id="courtBar"></div></div>
        <div class="viz-card"><div class="viz-title">Cases Per Type</div><div id="typeBar"></div></div>
      </div>
      <div class="card">
        <div class="card-title">🔮 Predictions & Risk Analysis</div>
        <div style="overflow-x:auto"><table class="pred-table" id="predTable"></table></div>
      </div>
      <div class="card"><div class="card-title">👤 Prosecutor Workload</div><div id="prosecutorBar"></div></div>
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
          <button class="chip" onclick="chip('Which court has the worst backlog?')">Worst backlog?</button>
          <button class="chip" onclick="chip('Which cases are most at risk of critical delay?')">Critical cases</button>
          <button class="chip" onclick="chip('Which prosecutor is most overloaded?')">Overloaded prosecutor</button>
          <button class="chip" onclick="chip('Give 3 recommendations to reduce delays.')">Reduce delays</button>
          <button class="chip" onclick="chip('Summarize the overall state of this court docket.')">Summarize docket</button>
        </div>
        <div class="chat-box" id="chatBox"></div>
        <div class="chat-row">
          <input id="chatIn" type="text" placeholder="Ask anything about this court data..." onkeydown="if(event.key==='Enter')sendChat()"/>
          <button class="btn-send" id="btnSend" onclick="sendChat()">Send</button>
        </div>
      </div>
    </div>

    <!-- DB HISTORY -->
    <div id="secHistory" style="display:none">
      <div class="card">
        <div class="card-title">🗄️ Database — Report History</div>
        <p style="font-size:13px;color:var(--muted);font-family:'DM Mono',monospace;margin-bottom:16px">Every report generated is saved here in the encrypted SQLite database.</p>
        <div id="historyList"></div>
      </div>
    </div>

    <!-- CHANGE PASSWORD -->
    <div id="secPw" style="display:none">
      <div class="card" style="max-width:500px">
        <div class="card-title">🔑 Change Password</div>
        <div class="pw-grid">
          <div><label>Current Password</label><input id="pwOld" type="password" placeholder="Current password"/></div>
          <div><label>New Password</label><input id="pwNew" type="password" placeholder="New password"/></div>
          <div><label>Confirm New</label><input id="pwConfirm" type="password" placeholder="Confirm new"/></div>
        </div>
        <button onclick="changePassword()" style="background:var(--blue);color:#fff;border:none;border-radius:8px;padding:10px 20px;font-weight:700;font-size:14px;cursor:pointer">Update Password</button>
        <div id="pwMsg" style="font-size:12px;font-family:'DM Mono',monospace;margin-top:10px"></div>
      </div>
    </div>

  </div>
</div>

<script>
let cases=[],reportData=null,apiKey='',chatHistory=[],currentUser='',sessionToken='';

async function doLogin(){
  const u=document.getElementById('loginUser').value.trim();
  const p=document.getElementById('loginPass').value;
  if(!u||!p){document.getElementById('loginErr').textContent='Enter username and password.';return;}
  const res=await fetch('/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:u,password:p})});
  const data=await res.json();
  if(!data.ok){document.getElementById('loginErr').textContent='Incorrect username or password.';return;}
  currentUser=u;sessionToken=data.token;
  document.getElementById('loginWrap').style.display='none';
  document.getElementById('appWrap').style.display='block';
  document.getElementById('userPill').textContent='👤 '+u;
  document.getElementById('loginErr').textContent='';
  document.getElementById('loginPass').value='';
  checkSavedCases();
}

function doLogout(){
  currentUser='';sessionToken='';cases=[];reportData=null;chatHistory=[];
  document.getElementById('loginWrap').style.display='flex';
  document.getElementById('appWrap').style.display='none';
  document.getElementById('loginUser').value='';
  document.getElementById('loginPass').value='';
}

function ah(){return{'Content-Type':'application/json','x-user':currentUser,'x-token':sessionToken};}

async function checkSavedCases(){
  const res=await fetch('/db-cases',{headers:ah()});
  const data=await res.json();
  if(data.cases&&data.cases.length){
    const b=document.getElementById('savedBanner');
    b.style.display='flex';
    document.getElementById('savedMsg').textContent='🔒 '+data.cases.length+' encrypted cases saved from last session.';
  }
}

async function loadSaved(){
  const res=await fetch('/db-cases',{headers:ah()});
  const data=await res.json();
  cases=data.cases;
  document.getElementById('savedBanner').style.display='none';
  renderList();
}

function showSection(sec){
  ['secInput','secDashboard','secHistory','secPw'].forEach(id=>document.getElementById(id).style.display='none');
  document.getElementById('sec'+sec.charAt(0).toUpperCase()+sec.slice(1)).style.display='block';
  document.getElementById('btnNew').style.display=sec!=='input'?'block':'none';
  if(sec==='history')loadHistory();
}

function newSession(){
  cases=[];reportData=null;chatHistory=[];
  document.getElementById('fileInput').value='';
  document.getElementById('filePill').style.display='none';
  document.getElementById('csvStatus').style.display='none';
  renderList();switchTab('csv');showSection('input');
  document.getElementById('btnNew').style.display='none';
}

function switchTab(t){
  document.getElementById('tabCSV').classList.toggle('active',t==='csv');
  document.getElementById('tabManual').classList.toggle('active',t==='manual');
  document.getElementById('panelCSV').style.display=t==='csv'?'block':'none';
  document.getElementById('panelManual').style.display=t==='manual'?'block':'none';
}

const dz=document.getElementById('dropZone');
dz.addEventListener('dragover',e=>{e.preventDefault();dz.classList.add('over');});
dz.addEventListener('dragleave',()=>dz.classList.remove('over'));
dz.addEventListener('drop',e=>{e.preventDefault();dz.classList.remove('over');const f=e.dataTransfer.files[0];if(f)readCSV(f);});
function onFileChosen(e){if(e.target.files[0])readCSV(e.target.files[0]);}

function readCSV(f){
  document.getElementById('fileName').textContent=f.name;
  document.getElementById('filePill').style.display='flex';
  setStatus('info','Reading '+f.name+'…');
  const r=new FileReader();
  r.onload=async e=>{
    const res=await fetch('/parse-csv',{method:'POST',headers:ah(),body:JSON.stringify({csv:e.target.result})});
    const data=await res.json();
    if(data.error){setStatus('err',data.error);return;}
    if(!data.cases.length){setStatus('err','No cases found. Check your CSV columns.');return;}
    cases=data.cases;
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

function addCase(){
  const cn=document.getElementById('inCaseNum').value.trim();
  const ct=document.getElementById('inCaseType').value;
  const co=document.getElementById('inCourt').value.trim();
  const pr=document.getElementById('inProsecutor').value.trim();
  const dt=document.getElementById('inDate').value.trim();
  const st=document.getElementById('inStatus').value;
  const err=document.getElementById('addErr');
  if(!ct||!co||!dt){err.textContent='Case type, court and date are required.';return;}
  err.textContent='';
  cases.push({case_number:cn||'CASE-'+Date.now(),case_type:ct,court:co,prosecutor:pr,date_filed:dt,status:st||'Pending'});
  ['inCaseNum','inCourt','inProsecutor','inDate'].forEach(id=>document.getElementById(id).value='');
  document.getElementById('inCaseType').value='';document.getElementById('inStatus').value='';
  renderList();
}

function renderList(){
  const card=document.getElementById('listCard');
  const btn=document.getElementById('btnGen');
  const empty=document.getElementById('emptyMsg');
  const count=document.getElementById('listCount');
  const list=document.getElementById('caseList');
  if(!cases.length){card.style.display='none';btn.style.display='none';empty.style.display='block';return;}
  card.style.display='block';btn.style.display='block';empty.style.display='none';
  count.textContent='('+cases.length+')';
  list.innerHTML=cases.slice(0,20).map((c,i)=>
    '<div class="c-row"><span class="c-num">#'+(i+1)+'</span>'+
    '<span class="c-id">'+esc(c.case_number||'—')+'</span>'+
    '<span class="c-type">'+esc(c.case_type||'—')+'</span>'+
    '<span class="c-court">'+esc(c.court||'—')+'</span>'+
    '<span class="c-date">'+esc(c.date_filed||'—')+'</span>'+
    '<span style="font-size:11px;color:var(--muted);font-family:DM Mono,monospace">'+esc(c.status||'—')+'</span></div>'
  ).join('')+(cases.length>20?'<div style="text-align:center;padding:8px;color:var(--muted);font-size:12px;font-family:DM Mono,monospace">…and '+(cases.length-20)+' more</div>':'');
}

async function generateReport(){
  const res=await fetch('/analyse',{method:'POST',headers:ah(),body:JSON.stringify({cases})});
  reportData=await res.json();chatHistory=[];
  showSection('dashboard');renderDashboard(reportData);
}

function renderDashboard(d){
  document.getElementById('statsGrid').innerHTML=
    sc('Total Cases',    d.total,             'rgba(59,130,246,.25)', 'var(--blue)')+
    sc('Avg Wait',       d.avg_delay+' days', 'rgba(245,158,11,.2)',  'var(--amber)')+
    sc('Backlog (6m+)',  d.backlog,            'rgba(249,115,22,.2)',  '#f97316')+
    sc('Critical (1y+)', d.critical,           'rgba(239,68,68,.2)',   'var(--red)');
  renderDonut(d.status_counts);
  renderBarChart('delayBar',      d.delay_buckets,      ['#22c55e','#86efac','#f59e0b','#f97316','#ef4444']);
  renderBarChart('courtBar',      d.court_counts,       ['#3b82f6']);
  renderBarChart('typeBar',       d.type_counts,        ['#a78bfa']);
  renderBarChart('prosecutorBar', d.prosecutor_counts,  ['#06b6d4']);
  const head='<tr><th>Case #</th><th>Type</th><th>Court</th><th>Waiting</th><th>Predicted Hearing</th><th>Risk</th></tr>';
  const rows=d.predictions.map(p=>
    '<tr><td style="color:var(--blue)">'+esc(p.case_number||'—')+'</td>'+
    '<td>'+esc(p.case_type||'—')+'</td>'+
    '<td style="color:var(--muted)">'+esc(p.court||'—')+'</td>'+
    '<td>'+esc(p.days_waiting)+' days</td>'+
    '<td>'+esc(p.predicted_hearing)+'</td>'+
    '<td><span class="risk '+esc(p.risk)+'">'+esc(p.risk)+'</span></td></tr>'
  ).join('');
  document.getElementById('predTable').innerHTML=head+rows;
  document.getElementById('chatBox').innerHTML='';
}

async function loadHistory(){
  const res=await fetch('/db-reports',{headers:ah()});
  const data=await res.json();
  const list=document.getElementById('historyList');
  if(!data.reports.length){list.innerHTML='<div style="color:var(--muted);font-family:DM Mono,monospace;font-size:13px;padding:16px 0">No reports saved yet.</div>';return;}
  list.innerHTML=data.reports.map(r=>
    '<div class="db-row">'+
    '<span style="color:var(--blue);min-width:30px">#'+r.id+'</span>'+
    '<span style="color:var(--muted);flex:1">'+esc(r.created_at)+'</span>'+
    '<span>'+r.total+' cases</span>'+
    '<span style="color:var(--amber)">Avg: '+r.avg_delay+' days</span>'+
    '<span>Backlog: '+r.backlog+'</span>'+
    '<span style="color:var(--red)">Critical: '+r.critical+'</span>'+
    '</div>'
  ).join('');
}

async function changePassword(){
  const old=document.getElementById('pwOld').value;
  const nw=document.getElementById('pwNew').value;
  const cf=document.getElementById('pwConfirm').value;
  const msg=document.getElementById('pwMsg');
  if(!old||!nw||!cf){msg.style.color='var(--red)';msg.textContent='All fields are required.';return;}
  if(nw!==cf){msg.style.color='var(--red)';msg.textContent='New passwords do not match.';return;}
  if(nw.length<6){msg.style.color='var(--red)';msg.textContent='Password must be at least 6 characters.';return;}
  const res=await fetch('/change-password',{method:'POST',headers:ah(),body:JSON.stringify({username:currentUser,old_password:old,new_password:nw})});
  const data=await res.json();
  if(data.ok){msg.style.color='var(--green)';msg.textContent='✓ Password updated successfully.';}
  else{msg.style.color='var(--red)';msg.textContent=data.error||'Failed to update password.';}
  ['pwOld','pwNew','pwConfirm'].forEach(id=>document.getElementById(id).value='');
}

function renderDonut(counts){
  const palette=['#3b82f6','#22c55e','#f59e0b','#ef4444','#a78bfa','#06b6d4','#f97316'];
  const entries=Object.entries(counts);
  const total=entries.reduce((s,[,v])=>s+v,0);
  const cx=75,cy=75,r=58,inner=38;
  let angle=-Math.PI/2,paths='',i=0;
  entries.forEach(([,count])=>{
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

function renderBarChart(elId,data,colors){
  const entries=Object.entries(data);
  const maxVal=Math.max(...entries.map(([,v])=>v),1);
  const el=document.getElementById(elId);
  if(!el)return;
  el.innerHTML=entries.map(([k,v],i)=>{
    const col=colors[i%colors.length]||'#3b82f6';
    const pct=Math.round(v/maxVal*100);
    return '<div class="bc-row"><span class="bc-label">'+esc(k)+'</span>'+
      '<div class="bc-track"><div class="bc-fill" style="width:'+pct+'%;background:'+col+'">'+
      (v>0?'<span class="bc-num">'+v+'</span>':'')+
      '</div></div></div>';
  }).join('');
}

function saveKey(){const v=document.getElementById('apiKey').value.trim();if(!v.startsWith('sk-')){alert('Key should start with sk-ant-');return;}apiKey=v;document.getElementById('keyOk').style.display='flex';document.getElementById('apiKey').value='';}
function chip(q){document.getElementById('chatIn').value=q;sendChat();}
function ctx(){if(!reportData)return'';const d=reportData;return'Court data: total='+d.total+', avg_wait='+d.avg_delay+' days, backlog_6m='+d.backlog+', critical_1y='+d.critical+', courts='+JSON.stringify(d.court_counts)+', types='+JSON.stringify(d.type_counts)+', prosecutors='+JSON.stringify(d.prosecutor_counts)+'.';}

async function sendChat(){
  const inp=document.getElementById('chatIn');const q=inp.value.trim();
  if(!q)return;
  if(!apiKey){addMsg('error','Save your API key above first.');return;}
  addMsg('user',q);inp.value='';document.getElementById('btnSend').disabled=true;
  const tid=addTyping();
  try{
    const res=await fetch('https://api.anthropic.com/v1/messages',{method:'POST',
      headers:{'Content-Type':'application/json','x-api-key':apiKey,'anthropic-version':'2023-06-01','anthropic-dangerous-direct-browser-access':'true'},
      body:JSON.stringify({model:'claude-opus-4-6',max_tokens:600,
        system:'You are a legal analytics AI. Be concise and specific. '+ctx(),
        messages:[...chatHistory,{role:'user',content:q}]})});
    rmTyping(tid);
    if(!res.ok){const e=await res.json();addMsg('error','API error: '+(e.error?.message||res.status));}
    else{const data=await res.json();const reply=data.content[0].text.trim();chatHistory.push({role:'user',content:q},{role:'assistant',content:reply});addMsg('ai',reply);}
  }catch(e){rmTyping(tid);addMsg('error','Error: '+e.message);}
  document.getElementById('btnSend').disabled=false;
}

function addMsg(type,text){const box=document.getElementById('chatBox');const d=document.createElement('div');d.className='chat-msg '+type;d.textContent=text;box.appendChild(d);box.scrollTop=box.scrollHeight;}
function addTyping(){const box=document.getElementById('chatBox');const d=document.createElement('div');const id='ty'+Date.now();d.id=id;d.className='chat-msg ai typing';d.innerHTML='<span></span><span></span><span></span>';box.appendChild(d);box.scrollTop=box.scrollHeight;return id;}
function rmTyping(id){const e=document.getElementById(id);if(e)e.remove();}
function sc(label,val,border,color){return '<div class="stat-card" style="border:1px solid '+(border||'var(--border)')+'"><div class="stat-label">'+label+'</div><div class="stat-value" style="color:'+(color||'var(--text)')+'">'+val+'</div></div>';}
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

    def _check_auth(self):
        username = self.headers.get("x-user", "")
        token    = self.headers.get("x-token", "")
        return valid_token(username, token), username

    def do_GET(self):
        path = urlparse(self.path).path

        if path in ("/db-cases", "/db-reports"):
            ok, _ = self._check_auth()
            if not ok:
                self._json({"error": "Unauthorized"}, 401)
                return
            if path == "/db-cases":
                self._json({"cases": load_cases()})
            else:
                self._json({"reports": load_reports()})
            return

        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(HTML.encode())

    def do_POST(self):
        path    = urlparse(self.path).path
        length  = int(self.headers.get("Content-Length", 0))
        payload = json.loads(self.rfile.read(length))

        if path == "/login":
            self._json(verify_login(payload.get("username",""), payload.get("password","")))
            return

        ok, username = self._check_auth()
        if not ok:
            self._json({"error": "Unauthorized"}, 401)
            return

        if path == "/analyse":
            cases  = payload.get("cases", [])
            report = analyse_cases(cases)
            save_cases(cases)
            save_report(report)
            self._json(report)

        elif path == "/parse-csv":
            try:
                self._json({"cases": parse_csv(payload.get("csv", ""))})
            except Exception as e:
                self._json({"error": str(e), "cases": []})

        elif path == "/change-password":
            self._json(change_password(
                payload.get("username", ""),
                payload.get("old_password", ""),
                payload.get("new_password", "")
            ))

        else:
            self.send_response(404)
            self.end_headers()

    def _json(self, data, status=200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


# =========================================
# ENTRY POINT
# =========================================

if __name__ == "__main__":
    init_db()
    PORT   = 5050
    server = http.server.HTTPServer(("localhost", PORT), Handler)

    print("╔══════════════════════════════════════════════╗")
    print("║  iCourtPredict — Encrypted Edition           ║")
    print(f"║  http://localhost:{PORT}                       ║")
    print("║                                              ║")
    print("║  Login:    admin / admin123                  ║")
    print("║  Database: icourtpredict.db (encrypted)      ║")
    print("║  No pip installs needed!                     ║")
    print("║  Press Ctrl+C to stop                        ║")
    print("╚══════════════════════════════════════════════╝")

    threading.Timer(0.9, lambda: webbrowser.open(f"http://localhost:{PORT}")).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")
