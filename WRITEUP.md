**Matching approach**

The scraper reads every Bellhaven community from the website (all 3 pages of the directory plus the homepage, since Findlay only appears there) and stops if it finds fewer than the 35 the site says it serves. The matcher compares each location to all 121 CRM accounts, not just Bellhaven's, by normalized street address and zip (so "Stewart Road" and "Stewart Rd" match), with street + city and name + city as backups. That's what caught the decoys: the Amberly Manor in Colorado and the Union Square at a different address are different places.

For each match it decides what's wrong: wrong parent, old name, bad address, wrong care type, or duplicates. When the same building is in the CRM more than once, it keeps the copy with revenue, then the one already under Bellhaven, then contacts, then the matching phone, and marks the others Inactive with duplicate_of_account. Before any parent change it checks the CHOW SOP: if revenue and AR are both above zero, the old account is left alone, a new account is created under the right parent, and chow_current_account links them. Accounts under Bellhaven that are gone from the site get Needs Review and a note, since I couldn't confirm who owns them now. One deviation: Sandusky was sold to Millstone, which already has an account at that address, so I linked to it instead of creating a duplicate.

Nothing is written until I approve a card. Decisions are saved, so the daily run never re-proposes something already approved or rejected. I approved 30 and rejected 1 (Ashtabula: the change would overwrite a PO Box billing address with the street address, and I won't change billing info without checking with billing).

**How I used AI**

I built this with Claude Code. It wrote most of the code; I made the decisions (which copy to keep, Sandusky, the Ashtabula reject), checked the results against the website and CRM, and reviewed every card. I also had a separate AI agent with no context try to break the system. It found real bugs (a double-click could create an account twice, a half-finished CHOW could get re-proposed wrong), which I fixed and retested. A second agent reviewed all 31 proposals independently and reached the same 30 approve / 1 reject.

**What I'd build next**

Use the administrator name and phone from the website as extra match evidence, let the reviewer pick a different survivor on a duplicate card, propose phone and care-type fixes, and run the daily job on a server (cron or GitHub Actions) with a shared decisions store instead of a local file.
