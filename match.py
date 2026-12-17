"""Step 2: match website locations to CRM accounts and propose fixes.

Reads  data/locations.json (from scrape.py) and the live CRM.
Writes data/proposals.json (changes waiting for review) and data/match_report.json
(every location and what it matched, including the ones that need no change).

Nothing here writes to the CRM. The review app applies a proposal only after approval.
"""
import json
import re
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path

import crm
import decisions

DATA = Path(__file__).parent / "data"
BELLHAVEN_PARENT_NAME = "Bellhaven Senior Living (Parent Account)"

# The website and the CRM use different words for the same care type.
CARE_MAP = {
    "Short-Term Rehabilitation & Nursing": "Skilled Nursing",
    "Memory Support": "Memory Care",
    "Assisted Living": "Assisted Living",
    "Independent Living": "Independent Living",
}

# "Blvd" and "Boulevard" are the same street. Normalize both sides before comparing.
STREET_WORDS = {
    "street": "st", "avenue": "ave", "road": "rd", "drive": "dr", "boulevard": "blvd",
    "lane": "ln", "pike": "pike", "pk": "pike", "court": "ct", "place": "pl",
    "parkway": "pkwy", "highway": "hwy", "circle": "cir", "terrace": "ter",
    "north": "n", "south": "s", "east": "e", "west": "w",
    "northwest": "nw", "northeast": "ne", "southwest": "sw", "southeast": "se",
}


def norm_street(street):
    words = re.sub(r"[^a-z0-9 ]", " ", (street or "").lower()).split()
    return " ".join(STREET_WORDS.get(w, w) for w in words)


def norm_name(name):
    return re.sub(r"[^a-z0-9 ]", " ", (name or "").lower().replace("&", " and ")).split()


def name_similarity(a, b):
    return SequenceMatcher(None, " ".join(norm_name(a)), " ".join(norm_name(b))).ratio()


def is_retired(acct):
    """Accounts already marked as a duplicate or replaced by a CHOW account are history, not candidates."""
    return bool(acct["duplicate_of_account"] or acct["chow_current_account"])


def needs_chow(acct):
    """SOP: revenue history AND outstanding AR > 0 means billing needs the old account preserved."""
    return acct["lifetime_revenue"] > 0 and acct["outstanding_ar"] > 0


def find_candidates(loc, accounts):
    """CRM accounts that are the same physical facility as a website location, and why."""
    loc_street, found = norm_street(loc["street"]), []
    for a in accounts:
        same_street = norm_street(a["billing_street"]) == loc_street
        same_zip = a["billing_zip"] == loc["zip"]
        same_city = a["billing_city"].lower() == loc["city"].lower() and a["billing_state"] == loc["state"]
        same_name = norm_name(a["name"]) == norm_name(loc["name"])
        if same_street and same_zip:
            found.append((a, "same street address and zip"))
        elif same_street and same_city:
            found.append((a, "same street address and city (zip differs)"))
        elif same_name and same_city:
            found.append((a, "same name and city (street differs)"))
    return found


def survivor_rank(acct, loc):
    """When several accounts are the same facility, keep the one with the most history.
    Order: revenue history, already under Bellhaven, has contacts, phone matches the site,
    name closest to the site, then account id so the choice is the same on every run."""
    return (
        acct["lifetime_revenue"] > 0,
        acct["parent_name"] == BELLHAVEN_PARENT_NAME,
        acct["_contacts"] > 0,
        acct["phone"] == loc["phone"],
        name_similarity(acct["name"], loc["name"]),
        acct["account_id"],
    )


def why_kept(keep, dup, loc):
    """Say in words which tie-breaker actually decided between two copies."""
    checks = [
        (keep["lifetime_revenue"] > 0, dup["lifetime_revenue"] > 0, "it has revenue history"),
        (keep["parent_name"] == BELLHAVEN_PARENT_NAME, dup["parent_name"] == BELLHAVEN_PARENT_NAME, "it is already under Bellhaven"),
        (keep["_contacts"] > 0, dup["_contacts"] > 0, "it has contacts"),
        (keep["phone"] == loc["phone"], dup["phone"] == loc["phone"], "its phone matches the website"),
    ]
    for k, d, reason in checks:
        if k != d:
            return f"Kept the other account because {reason} and this one does not."
    return ("Tie: neither has revenue, contacts or a website phone match, and neither is under Bellhaven "
            f"(parents: {keep['parent_name'] or 'none'} vs {dup['parent_name'] or 'none'}). Kept the account whose name "
            "is closest to the website name. A reviewer may prefer another copy.")


def account_fields_from_site(loc, parent_id):
    return {
        "name": loc["name"],
        "parent_id": parent_id,
        "billing_street": loc["street"],
        "billing_city": loc["city"],
        "billing_state": loc["state"],
        "billing_zip": loc["zip"],
        "care_type": CARE_MAP.get(loc["care_offerings"][0], loc["care_offerings"][0]) if loc["care_offerings"] else "",
        "phone": loc["phone"],
        "status": "Active",
    }


def acct_summary(a):
    return (f"{a['name']} ({a['account_id']}) | {a['billing_street']}, {a['billing_city']}, "
            f"{a['billing_state']} {a['billing_zip']} | parent: {a['parent_name'] or 'none'} | "
            f"status: {a['status']} | revenue ${a['lifetime_revenue']:,} | AR ${a['outstanding_ar']:,}")


def site_summary(loc):
    return (f"Website: {loc['name']} | {loc['street']}, {loc['city']}, {loc['state']} {loc['zip']} | "
            f"{', '.join(loc['care_offerings'])} | {loc['url']}")


def proposal(kind, key, title, evidence, actions, account=None, loc=None):
    return {"key": f"{kind}:{key}", "type": kind, "title": title,
            "account_id": account["account_id"] if account else "",
            "location_url": loc["url"] if loc else "",
            "evidence": evidence, "actions": actions}


def build(locations, accounts, today, waiting_ids=()):
    """waiting_ids: accounts touched by an approval that has not finished. Leave those alone until it does."""
    by_id = {a["account_id"]: a for a in accounts}
    parent = next(a for a in accounts if a["name"] == BELLHAVEN_PARENT_NAME)
    pid = parent["account_id"]
    facilities = [a for a in accounts if a["parent_id"] or "(Parent Account)" not in a["name"]]
    live = [a for a in facilities if not is_retired(a)]
    tag = f"[Bellhaven sync {today}]"

    proposals, report, matched_ids = [], [], set()

    for loc in locations:
        cands = find_candidates(loc, live)
        if any(a["account_id"] in waiting_ids for a, _ in cands):
            report.append({"location": loc["name"], "result": "waiting on an unfinished approval"})
            matched_ids.update(a["account_id"] for a, _ in cands)
            continue
        if not cands:
            proposals.append(proposal(
                "new_account", loc["url"], f"Create account: {loc['name']}",
                [site_summary(loc), "No CRM account at this street address, or with this name in this city.",
                 f"Searched all {len(accounts)} accounts under every parent, not only Bellhaven."],
                [{"op": "create", "ref": "new",
                  "fields": {**account_fields_from_site(loc, pid), "note": f"{tag} Created from {loc['url']}"}}],
                loc=loc))
            report.append({"location": loc["name"], "result": "no CRM account"})
            continue

        cands.sort(key=lambda c: survivor_rank(c[0], loc), reverse=True)
        keep, keep_reason = cands[0]
        matched_ids.update(a["account_id"] for a, _ in cands)
        issues = []

        # Extra accounts at the same facility are duplicates of the one we keep.
        for dup, why in cands[1:]:
            issues.append("duplicate")
            proposals.append(proposal(
                "duplicate", f"{dup['account_id']}->{keep['account_id']}",
                f"Mark duplicate: {dup['name']} ({dup['account_id']}) is a copy of {keep['name']} ({keep['account_id']})",
                [site_summary(loc), "Keep: " + acct_summary(keep), "Retire: " + acct_summary(dup),
                 f"Match reason: {why}.",
                 why_kept(keep, dup, loc)],
                [{"op": "update", "account_id": dup["account_id"],
                  "fields": {"duplicate_of_account": keep["account_id"], "status": "Inactive",
                             "note": f"{tag} Duplicate of {keep['account_id']} ({keep['name']}), same facility at {loc['street']}, {loc['city']}."}}],
                account=dup, loc=loc))

        # Wrong parent: re-parent directly, or follow the CHOW SOP.
        if keep["parent_id"] != pid:
            issues.append("wrong parent")
            ev = [site_summary(loc), "CRM: " + acct_summary(keep), f"Match reason: {keep_reason}.",
                  "The website lists this community as Bellhaven, so the parent should be Bellhaven Senior Living."]
            if needs_chow(keep):
                ev.append(f"CHOW SOP applies: revenue ${keep['lifetime_revenue']:,} AND outstanding AR ${keep['outstanding_ar']:,} > 0. "
                          "Old account stays exactly as it is; a new account is created under Bellhaven and linked.")
                proposals.append(proposal(
                    "chow", keep["account_id"], f"Change of ownership: new Bellhaven account for {loc['name']}",
                    ev,
                    [{"op": "create", "ref": "new",
                      "fields": {**account_fields_from_site(loc, pid),
                                 "note": f"{tag} New account after change of ownership. Previous account {keep['account_id']} kept for billing."}},
                     {"op": "update", "account_id": keep["account_id"], "fields": {"chow_current_account": "$new"}}],
                    account=keep, loc=loc))
                report.append({"location": loc["name"], "account": keep["account_id"], "result": "; ".join(issues)})
                continue  # the new account is built from the site, so no rename or address fix on the old one
            ev.append(f"CHOW SOP checked: revenue ${keep['lifetime_revenue']:,}, AR ${keep['outstanding_ar']:,}. "
                      "Not both above zero, so re-parent the existing account.")
            proposals.append(proposal(
                "reparent", f"{keep['account_id']}->{pid}",
                f"Move {keep['name']} to Bellhaven (from {keep['parent_name'] or 'no parent'})", ev,
                [{"op": "update", "account_id": keep["account_id"],
                  "fields": {"parent_id": pid,
                             "note": f"{tag} Re-parented from {keep['parent_name'] or 'no parent'} to Bellhaven per website."}}],
                account=keep, loc=loc))

        if keep["name"] != loc["name"]:
            issues.append("name differs")
            proposals.append(proposal(
                "rename", f"{keep['account_id']}:{loc['name']}", f"Rename {keep['name']} -> {loc['name']}",
                [site_summary(loc), "CRM: " + acct_summary(keep), f"Match reason: {keep_reason}.",
                 f"Name similarity {name_similarity(keep['name'], loc['name']):.0%}. The website shows the current name."],
                [{"op": "update", "account_id": keep["account_id"], "fields": {"name": loc["name"]}}],
                account=keep, loc=loc))

        if norm_street(keep["billing_street"]) != norm_street(loc["street"]) or keep["billing_zip"] != loc["zip"]:
            issues.append("address differs")
            proposals.append(proposal(
                "address_fix", f"{keep['account_id']}:{loc['street']}|{loc['zip']}",
                f"Fix address for {keep['name']}",
                [site_summary(loc), "CRM: " + acct_summary(keep), f"Match reason: {keep_reason}.",
                 "Formatting-only differences (Blvd vs Boulevard) are ignored; this one is a real difference."]
                + (["The CRM has a PO Box. That can be a deliberate billing mailing address; reject if billing "
                    "mail should keep going there."] if "po box" in keep["billing_street"].lower() else []),
                [{"op": "update", "account_id": keep["account_id"],
                  "fields": {"billing_street": loc["street"], "billing_city": loc["city"],
                             "billing_state": loc["state"], "billing_zip": loc["zip"]}}],
                account=keep, loc=loc))

        site_care = [CARE_MAP.get(c, c) for c in loc["care_offerings"]]
        if site_care and keep["care_type"] not in site_care:
            issues.append("care type differs")
            proposals.append(proposal(
                "care_type_fix", f"{keep['account_id']}:{site_care[0]}",
                f"Care type for {keep['name']}: {keep['care_type'] or 'blank'} -> {site_care[0]}",
                [site_summary(loc), "CRM: " + acct_summary(keep)],
                [{"op": "update", "account_id": keep["account_id"], "fields": {"care_type": site_care[0]}}],
                account=keep, loc=loc))

        report.append({"location": loc["name"], "account": keep["account_id"],
                       "result": "; ".join(issues) if issues else "confirmed match, no change"})

    # Accounts under Bellhaven in the CRM that are not on the website any more.
    for a in live:
        if a["parent_id"] != pid or a["account_id"] in matched_ids or a["account_id"] in waiting_ids:
            continue
        others = [o for o in live if o["account_id"] != a["account_id"]
                  and norm_street(o["billing_street"]) == norm_street(a["billing_street"])
                  and o["billing_zip"] == a["billing_zip"]]
        ev = ["CRM: " + acct_summary(a),
              f"Not found among the {len(locations)} communities on the Bellhaven website (directory + homepage)."]
        if others:
            new_owner = others[0]
            ev += ["Another account exists at the same address: " + acct_summary(new_owner),
                   f"Evidence the facility now belongs to {new_owner['parent_name'] or 'another owner'}."]
            if needs_chow(a):
                ev.append(f"CHOW SOP applies: revenue ${a['lifetime_revenue']:,} AND AR ${a['outstanding_ar']:,} > 0. "
                          "Old account stays as it is. The new owner's account already exists, so link to it "
                          "instead of creating a second copy.")
                actions = [{"op": "update", "account_id": a["account_id"],
                            "fields": {"chow_current_account": new_owner["account_id"]}}]
                kind, title = "chow", f"Change of ownership: {a['name']} -> {new_owner['name']}"
            else:
                ev.append("CHOW SOP checked: not both revenue and AR above zero. Retire as a duplicate of the new owner's account.")
                actions = [{"op": "update", "account_id": a["account_id"],
                            "fields": {"duplicate_of_account": new_owner["account_id"], "status": "Inactive",
                                       "note": f"{tag} Not on Bellhaven website; facility now {new_owner['name']} ({new_owner['account_id']})."}}]
                kind, title = "duplicate", f"Retire {a['name']}: facility now {new_owner['name']}"
            proposals.append(proposal(kind, f"{a['account_id']}->{new_owner['account_id']}", title, ev, actions, account=a))
        else:
            ev.append("No other account at this address, so the new owner is unknown. Flag for a person to check "
                      "instead of guessing (it may have been sold or closed).")
            proposals.append(proposal(
                "not_on_website", a["account_id"], f"Flag for review: {a['name']} is no longer on the Bellhaven website", ev,
                [{"op": "update", "account_id": a["account_id"],
                  "fields": {"status": "Needs Review",
                             "note": f"{tag} No longer listed on bellhaven website. Owner unknown; confirm sold or closed."}}],
                account=a))
        report.append({"account": a["account_id"], "name": a["name"], "result": "under Bellhaven but not on website"})

    return proposals, report


def load_accounts_with_contacts():
    accounts = crm.all_accounts()
    counts = {}
    for c in crm.all_contacts():
        counts[c["account_id"]] = counts.get(c["account_id"], 0) + 1
    for a in accounts:
        a["_contacts"] = counts.get(a["account_id"], 0)
    return accounts


def main():
    locations = json.loads((DATA / "locations.json").read_text())
    accounts = load_accounts_with_contacts()
    saved = decisions.load()

    # An approval that started but did not finish (for example the CRM went down mid-way) stays in the
    # queue as it was, and the accounts it touches are left alone so no contradicting proposal appears.
    unfinished = [v["proposal"] for v in saved.values() if v["decision"] == "in_progress" and "proposal" in v]
    waiting_ids = set()
    for p in unfinished:
        waiting_ids.update(a["account_id"] for a in p["actions"] if a.get("account_id"))
        waiting_ids.update(v for k, v in saved[p["key"]].get("progress", {}).items())

    proposals, report = build(locations, accounts, date.today().isoformat(), waiting_ids)

    # Safe re-runs: drop anything a reviewer already approved or rejected.
    decided = {k for k, v in saved.items() if v["decision"] in ("approved", "rejected")}
    skipped = [p for p in proposals if p["key"] in decided]
    proposals = unfinished + [p for p in proposals if p["key"] not in decided and p["key"] not in saved]
    if skipped:
        print(f"Skipped {len(skipped)} proposals already decided in an earlier review")
    if unfinished:
        print(f"Kept {len(unfinished)} unfinished approvals in the queue")

    tmp = DATA / "proposals.tmp"
    tmp.write_text(json.dumps(proposals, indent=2))
    tmp.replace(DATA / "proposals.json")  # swap in at once so the app never reads a half-written file
    (DATA / "match_report.json").write_text(json.dumps(report, indent=2))
    counts = {}
    for p in proposals:
        counts[p["type"]] = counts.get(p["type"], 0) + 1
    print(f"{len(locations)} locations, {len(accounts)} accounts -> {len(proposals)} proposals {counts}")


if __name__ == "__main__":
    main()
