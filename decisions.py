"""Decision store + the only code that writes to the CRM.

data/decisions.json remembers every approve/reject by proposal key, so a re-run never
asks about the same item twice. apply_proposal() runs only when a reviewer clicks Approve.
"""
import json
from datetime import datetime
from pathlib import Path

import crm

FILE = Path(__file__).parent / "data" / "decisions.json"


def load():
    return json.loads(FILE.read_text()) if FILE.exists() else {}


def save(decisions):
    FILE.parent.mkdir(exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(decisions, indent=2))
    tmp.replace(FILE)  # swap in the whole file at once, so a crash never leaves it half-written


def now():
    return datetime.now().isoformat(timespec="seconds")


def record(key, decision, proposal, reason="", results=None):
    decisions = load()
    decisions[key] = {"decision": decision, "decided_at": now(), "reason": reason,
                      "title": proposal["title"], "type": proposal["type"],
                      "results": results or [], "progress": decisions.get(key, {}).get("progress", {})}
    save(decisions)


def _save_progress(proposal, progress):
    """Remember half-finished work (a created account id) so a retry never creates a second one.
    The proposal is saved too, so the daily run keeps it in the queue until it finishes."""
    decisions = load()
    entry = decisions.setdefault(proposal["key"], {"decision": "in_progress"})
    entry.update(progress=progress, proposal=proposal)
    save(decisions)


def _existing_copy(fields):
    """An account with the same name, parent and street address already in the CRM, if any.
    Checked right before creating, so a double click, a timed-out create or a stale queue
    can't make a second copy."""
    for a in crm.find_accounts(street=fields["billing_street"], zip_code=fields["billing_zip"]):
        if a["name"] == fields["name"] and a["parent_id"] == fields["parent_id"]:
            return a
    return None


def apply_proposal(proposal):
    """Run a proposal's actions in order. Returns a list of what happened."""
    key = proposal["key"]
    progress = load().get(key, {}).get("progress", {})
    results = []

    for action in proposal["actions"]:
        if action["op"] == "create":
            if progress.get("new"):  # created on an earlier attempt that did not finish
                results.append(f"Already created {progress['new']} on an earlier attempt, reusing it")
                continue
            existing = _existing_copy(action["fields"])
            if existing:
                progress["new"] = existing["account_id"]
                _save_progress(proposal, progress)
                results.append(f"{existing['account_id']} ({existing['name']}) already exists, reusing it instead of creating a copy")
                continue
            created = crm.create_account(action["fields"])
            progress["new"] = created["account_id"]
            _save_progress(proposal, progress)
            results.append(f"Created account {created['account_id']} ({action['fields']['name']})")

        elif action["op"] == "update":
            current = crm.get_account(action["account_id"])
            fields = {}
            for field, value in action["fields"].items():
                if value == "$new":
                    value = progress["new"]  # the id of the account created earlier in this proposal
                if field == "note" and current.get("note"):
                    value = current["note"] + "\n" + value  # add to the note, never overwrite it
                if current.get(field) != value:
                    fields[field] = value
            if not fields:
                results.append(f"{action['account_id']}: already up to date, nothing to change")
                continue
            crm.update_account(action["account_id"], fields)
            changes = ", ".join(f"{f}: {current.get(f) or '(blank)'!r} -> {v!r}" for f, v in fields.items() if f != "note")
            results.append(f"Updated {action['account_id']}: {changes or 'note added'}")

    return results
