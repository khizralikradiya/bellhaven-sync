# Bellhaven CRM sync

Keeps Clipboard's CRM in line with Bellhaven's website: scrape the locations, match them to CRM accounts, review proposed fixes in a local app, and write to the CRM only on approval.

## Setup

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
echo "CRM_TOKEN=your_token" > .env
```

## Run

```
.venv/bin/python run_pipeline.py   # scrape + match -> data/proposals.json
.venv/bin/python app.py            # review app at http://localhost:5050
```

## Files

| File | What it does |
| --- | --- |
| `scrape.py` | Reads all Bellhaven communities from the website into `data/locations.json`. Stops if the count doesn't match the site's own total. |
| `match.py` | Matches locations to CRM accounts and writes proposals (re-parent, CHOW, duplicate, rename, address/care fixes, new account, not on website). Skips anything already decided. |
| `app.py` | Review app. Shows evidence and the exact field changes; Approve writes, Reject writes nothing. |
| `decisions.py` | The only code that writes to the CRM. Saves every decision and progress so re-runs and retries are safe. |
| `crm.py` | Small API client. Token comes from `.env`, never the code. |
| `schedule/` | `run_daily.sh` (lock + dated log) and `crontab.txt` (daily at 6 AM). |

## Rules followed

- Status values: Active, Inactive, Needs Review. No deletes or merges.
- Duplicates: `duplicate_of_account` = survivor + Inactive.
- CHOW SOP: if the account must move parent and has revenue > 0 and AR > 0, leave it as is, create a new account under the right parent, and set `chow_current_account` on the old one. Otherwise re-parent directly.

## Result of the review (Dec 17, 2026)

- 31 proposals reviewed: 30 approved, 1 rejected (Ashtabula: the change would overwrite a PO Box billing address). Every decision and reason is in `data/decisions.json`.
- CRM after review: 7 duplicates marked Inactive with `duplicate_of_account`, 3 CHOW links (Tiffin, Marietta, Sandusky), 4 re-parents, 9 renames, 1 zip fix, 6 new accounts, 2 accounts set to Needs Review.
- Re-running the pipeline afterwards proposes 0 changes.
- `data/crm_snapshot_initial.json` is the CRM as it was before any changes.
