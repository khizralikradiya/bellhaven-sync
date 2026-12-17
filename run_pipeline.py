"""Daily pipeline: scrape the website, then match against the CRM.

Writes the review queue (data/proposals.json). Never writes to the CRM itself;
changes land only when a reviewer approves them in the app.
"""
import match
import scrape

if __name__ == "__main__":
    scrape.main()   # stops the run if the site is down or the count looks wrong
    match.main()    # skips anything already approved or rejected
