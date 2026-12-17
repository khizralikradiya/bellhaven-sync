"""Step 3: the review app. Run:  .venv/bin/python app.py  then open http://localhost:5050

Shows every pending proposal with its evidence and the exact field changes.
Approve -> decisions.apply_proposal() writes to the CRM. Reject -> nothing is written.
Either way the decision is saved, so the daily run never proposes it again.
"""
import json
import threading
from pathlib import Path

from flask import Flask, redirect, render_template_string, request, url_for

import crm
import decisions

app = Flask(__name__)
WRITE_LOCK = threading.Lock()  # one approval at a time, so a double click can't run the same change twice
PROPOSALS = Path(__file__).parent / "data" / "proposals.json"

TYPE_LABELS = {
    "chow": "Change of ownership", "reparent": "Re-parent", "duplicate": "Duplicate",
    "new_account": "New account", "rename": "Rename", "address_fix": "Address fix",
    "care_type_fix": "Care type", "not_on_website": "Not on website",
}


def pending_proposals():
    """Proposals from the last pipeline run that nobody has decided yet."""
    if not PROPOSALS.exists():
        return []
    decided = {k for k, v in decisions.load().items() if v["decision"] in ("approved", "rejected")}
    return [p for p in json.loads(PROPOSALS.read_text()) if p["key"] not in decided]


ID_FIELDS = ("parent_id", "chow_current_account", "duplicate_of_account")


def show(field, value, accounts):
    """Show account ids with the account's name so a reviewer can read them."""
    if field in ID_FIELDS and value in accounts:
        return f"{accounts[value]['name']} ({value})"
    return value


def change_rows(proposal, accounts):
    """Turn a proposal's actions into readable rows: account, field, current value, new value."""
    rows = []
    for action in proposal["actions"]:
        if action["op"] == "create":
            for field, value in action["fields"].items():
                rows.append(("New account", field, "", show(field, value, accounts)))
        else:
            acct = accounts.get(action["account_id"], {})
            label = f"{acct.get('name', '?')} ({action['account_id']})"
            for field, value in action["fields"].items():
                new = "(id of the new account above)" if value == "$new" else show(field, value, accounts)
                current = "(existing note kept, this is added)" if field == "note" else show(field, acct.get(field, ""), accounts)
                if current == new:
                    continue  # unchanged field (for example the same city): nothing to review
                rows.append((label, field, current, new))
    return rows


PAGE = """
<!doctype html><html><head><meta charset="utf-8"><title>Bellhaven CRM review</title>
<style>
 *{box-sizing:border-box}
 body{margin:0;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",system-ui,sans-serif;background:#f4f5f7;color:#1d2330;font-size:14px}
 a{color:#2856c8;text-decoration:none} a:hover{text-decoration:underline}
 .top{background:#1d2330;color:#fff;padding:16px 0}
 .wrap{max-width:1080px;margin:0 auto;padding:0 20px}
 .top h1{margin:0;font-size:20px;font-weight:600} .top p{margin:4px 0 0;color:#aab2c3;font-size:13px}
 .stats{display:flex;gap:10px;margin-top:14px}
 .stat{background:#2b3345;border-radius:8px;padding:8px 14px;min-width:110px}
 .stat b{display:block;font-size:20px} .stat span{color:#aab2c3;font-size:12px}
 nav{display:flex;flex-wrap:wrap;gap:6px;margin:18px 0 6px}
 nav a{background:#fff;border:1px solid #dde1e8;border-radius:999px;padding:5px 12px;color:#3b4456;font-size:13px}
 nav a.on{background:#1d2330;border-color:#1d2330;color:#fff} nav a:hover{text-decoration:none;border-color:#9aa3b5}
 .flash{padding:12px 14px;border-radius:8px;margin:12px 0;background:#e7f6ec;border:1px solid #9fd3b0;color:#14532d}
 .flash.err{background:#fdecec;border-color:#f0a8a8;color:#7f1d1d}
 .card{background:#fff;border:1px solid #e3e6ec;border-radius:12px;margin:14px 0;box-shadow:0 1px 2px rgba(16,24,40,.05);overflow:hidden}
 .head{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;padding:14px 18px;border-bottom:1px solid #eef0f4}
 .head h3{margin:6px 0 0;font-size:16px;line-height:1.35}
 .links{white-space:nowrap;font-size:12.5px;padding-top:4px} .links a{margin-left:12px}
 .badge{display:inline-block;font-size:11.5px;font-weight:600;padding:3px 9px;border-radius:999px;background:#e8edfb;color:#2846a0;letter-spacing:.2px}
 .badge.chow{background:#fff1d6;color:#8a5300} .badge.duplicate{background:#f5e6f7;color:#7a2a8a}
 .badge.new_account{background:#e2f5e8;color:#16653a} .badge.not_on_website{background:#fde8e8;color:#9b1c1c}
 .badge.rename,.badge.address_fix,.badge.care_type_fix{background:#eef0f4;color:#3b4456}
 .body{padding:12px 18px 4px}
 .label{font-size:11.5px;font-weight:700;text-transform:uppercase;letter-spacing:.5px;color:#6b7385;margin:4px 0 6px}
 .ev{list-style:none;margin:0 0 12px;padding:0}
 .ev li{padding:6px 10px;border-radius:6px;margin:3px 0;background:#f8f9fb;line-height:1.45}
 .ev li b{display:inline-block;min-width:64px;color:#3b4456}
 .ev li.rule{background:#fff7e6;border-left:3px solid #e8a33a}
 table{border-collapse:collapse;width:100%;font-size:13px;margin:0 0 14px}
 th{font-size:11.5px;text-transform:uppercase;letter-spacing:.4px;color:#6b7385;text-align:left;padding:6px 8px;border-bottom:1px solid #e3e6ec}
 td{padding:6px 8px;border-bottom:1px solid #f0f1f4;vertical-align:top} td.f{color:#6b7385;font-family:ui-monospace,Menlo,monospace;font-size:12px}
 td.old{color:#8a91a1} td.new{color:#11703b;font-weight:600}
 .actions{display:flex;align-items:center;gap:8px;padding:12px 18px;background:#fafbfc;border-top:1px solid #eef0f4}
 .actions form{display:flex;gap:8px;align-items:center} .actions .sp{flex:1}
 button{font:inherit;padding:8px 16px;border-radius:8px;border:1px solid #c9ced8;background:#fff;cursor:pointer;font-weight:600}
 button:disabled{opacity:.5;cursor:wait} button.ok{background:#16803c;border-color:#16803c;color:#fff} button.ok:hover{background:#12692f}
 button.no{color:#9b1c1c;border-color:#f0b4b4} button.no:hover{background:#fdecec}
 input[type=text]{font:inherit;padding:8px 10px;border:1px solid #c9ced8;border-radius:8px;width:300px}
 .empty{background:#fff;border:1px dashed #c9ced8;border-radius:12px;padding:28px;text-align:center;color:#6b7385;margin:14px 0}
 .dec{font-size:11.5px;font-weight:700;padding:3px 9px;border-radius:999px;margin-left:6px}
 .dec.approved{background:#e2f5e8;color:#16653a} .dec.rejected{background:#fde8e8;color:#9b1c1c}
 .muted{color:#6b7385;font-size:12.5px}
</style></head><body>
<div class="top"><div class="wrap">
 <h1>Bellhaven CRM review</h1>
 <p>Each card is a proposed change from the daily website check. Nothing is written to the CRM until you approve it.</p>
 <div class="stats">
  <div class="stat"><b>{{ pending_count }}</b><span>Waiting for review</span></div>
  <div class="stat"><b>{{ approved_count }}</b><span>Approved</span></div>
  <div class="stat"><b>{{ rejected_count }}</b><span>Rejected</span></div>
 </div>
</div></div>
<div class="wrap">
<nav>
 <a class="{{ 'on' if page == 'pending' and not current }}" href="{{ url_for('index') }}">All pending ({{ pending_count }})</a>
 {% for t, label in labels.items() if counts.get(t) %}<a class="{{ 'on' if current == t }}" href="{{ url_for('index', type=t) }}">{{ label }} ({{ counts[t] }})</a>{% endfor %}
 <a class="{{ 'on' if page == 'history' }}" href="{{ url_for('history') }}">Decided ({{ decided_count }})</a>
</nav>
{% if msg %}<div class="flash {{ 'err' if err else '' }}">{{ msg }}</div>{% endif %}
{% block body %}{% endblock %}
</div></body></html>
"""

INDEX = PAGE.replace("{% block body %}{% endblock %}", """
{% if not proposals %}<div class="empty">Nothing waiting for review. The daily run (run_pipeline.py) will add anything new.</div>{% endif %}
{% for p in proposals %}
<div class="card">
 <div class="head">
  <div><span class="badge {{ p.type }}">{{ labels[p.type] }}</span><h3>{{ p.title }}</h3></div>
  <div class="links">
   {% if p.location_url %}<a href="{{ p.location_url }}" target="_blank">Website page &#8599;</a>{% endif %}
   {% if p.account_id %}<a href="{{ browser(p.account_id) }}" target="_blank">CRM account &#8599;</a>{% endif %}
  </div>
 </div>
 <div class="body">
  <div class="label">Evidence</div>
  <ul class="ev">{% for e in p.evidence %}{% set head, sep, rest = e.partition(': ') %}
   {% if sep and head in ('Website', 'CRM', 'Keep', 'Retire') %}<li><b>{{ head }}</b> {{ rest.split(' | http')[0] }}</li>
   {% elif 'SOP' in e %}<li class="rule">{{ e }}</li>
   {% else %}<li>{{ e }}</li>{% endif %}{% endfor %}
  </ul>
  <div class="label">Changes if approved</div>
  <table><tr><th>Account</th><th>Field</th><th>Now in CRM</th><th>After approval</th></tr>
  {% for acct, field, cur, new in rows(p) %}<tr><td>{{ acct }}</td><td class="f">{{ field }}</td><td class="old">{{ cur }}</td><td class="new">{{ new }}</td></tr>{% endfor %}
  </table>
 </div>
 <div class="actions">
  <form method="post" action="{{ url_for('decide') }}" onsubmit="this.querySelector('button').disabled=true">
   <input type="hidden" name="key" value="{{ p.key }}"><input type="hidden" name="decision" value="approved">
   <button class="ok">Approve and write to CRM</button></form>
  <span class="sp"></span>
  <form method="post" action="{{ url_for('decide') }}" onsubmit="this.querySelector('button').disabled=true">
   <input type="hidden" name="key" value="{{ p.key }}"><input type="hidden" name="decision" value="rejected">
   <input type="text" name="reason" placeholder="Why reject? (optional)"><button class="no">Reject</button></form>
 </div>
</div>
{% endfor %}""")

HISTORY = PAGE.replace("{% block body %}{% endblock %}", """
{% for key, d in decided %}
<div class="card">
 <div class="head"><div><span class="badge {{ d.type }}">{{ labels.get(d.type, d.type) }}</span>
  <span class="dec {{ d.decision }}">{{ d.decision|upper }}</span><h3>{{ d.title }}</h3></div>
  <div class="muted">{{ d.decided_at.replace('T', ' ') }}</div></div>
 <div class="body">
  {% if d.reason %}<div class="label">Reason</div><p>{{ d.reason }}</p>{% endif %}
  {% if d.results %}<div class="label">Written to the CRM</div><ul class="ev">{% for r in d.results %}<li>{{ r }}</li>{% endfor %}</ul>{% endif %}
 </div>
</div>
{% else %}<div class="empty">No decisions yet.</div>{% endfor %}""")


def common(**extra):
    pending = pending_proposals()
    decided = {k: v for k, v in decisions.load().items() if v["decision"] in ("approved", "rejected")}
    counts = {}
    for p in pending:
        counts[p["type"]] = counts.get(p["type"], 0) + 1
    approved = sum(1 for v in decided.values() if v["decision"] == "approved")
    return dict(labels=TYPE_LABELS, counts=counts, pending_count=len(pending), decided_count=len(decided),
                approved_count=approved, rejected_count=len(decided) - approved, current=request.args.get("type"),
                msg=request.args.get("msg"), err=request.args.get("err"), browser=crm.browser_url, **extra)


@app.get("/")
def index():
    proposals = pending_proposals()
    if request.args.get("type"):
        proposals = [p for p in proposals if p["type"] == request.args["type"]]
    try:
        accounts = {a["account_id"]: a for a in crm.all_accounts()}  # live values for the "Now in CRM" column
    except Exception as e:
        return f"<h1>Can't reach the CRM</h1><p>{e}</p><p>Nothing was changed. Refresh when it is back.</p>", 503
    return render_template_string(INDEX, proposals=proposals, rows=lambda p: change_rows(p, accounts), page="pending", **common())


@app.get("/history")
def history():
    decided = sorted(((k, v) for k, v in decisions.load().items() if v["decision"] in ("approved", "rejected")),
                     key=lambda kv: kv[1]["decided_at"], reverse=True)
    return render_template_string(HISTORY, decided=decided, page="history", **common())


@app.post("/decide")
def decide():
    key, decision = request.form.get("key", ""), request.form.get("decision", "")
    if decision not in ("approved", "rejected"):  # only these two exact values do anything
        return redirect(url_for("index", msg="Unknown decision, nothing done.", err=1))
    with WRITE_LOCK:
        proposal = next((p for p in pending_proposals() if p["key"] == key), None)
        if proposal is None:
            return redirect(url_for("index", msg="That proposal was already decided.", err=1))
        if decision == "rejected":
            decisions.record(key, "rejected", proposal, reason=request.form.get("reason", ""))
            return redirect(url_for("index", msg=f"Rejected: {proposal['title']}. Nothing written to the CRM."))
        try:
            results = decisions.apply_proposal(proposal)
        except Exception as e:  # leave it pending so it can be retried; progress is saved
            return redirect(url_for("index", msg=f"Write failed, still pending: {e}", err=1))
        decisions.record(key, "approved", proposal, results=results)
    return redirect(url_for("index", msg=f"Approved: {proposal['title']}. " + " | ".join(results)))


if __name__ == "__main__":
    app.run(port=5050, debug=False)
