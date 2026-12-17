"""Step 1: scrape every Bellhaven location from the website.

Output: data/locations.json, one record per community with
name, address, city, state, zip, care offerings, phone and source URL.
"""
import json
import re
import sys
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

SITE = "https://analyst-assessment-production.up.railway.app"
OUT = Path(__file__).parent / "data" / "locations.json"


def get_soup(url):
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()  # stop loudly if the site is down, never save a half list
    return BeautifulSoup(resp.text, "html.parser")


def community_links():
    """Collect every community page link.

    1. The homepage: new communities are announced there before they reach the
       directory (Bellhaven Meadows of Findlay was only linked from the homepage).
    2. The directory: follow 'Next' until there is none (no hard-coded page count).
    """
    links = []
    home = get_soup(SITE + "/")
    for a in home.select('a[href^="/communities/"]'):
        links.append(urljoin(SITE, a["href"]))

    url = SITE + "/communities"
    while url:
        soup = get_soup(url)
        for a in soup.select('a[href^="/communities/"]'):
            full = urljoin(SITE, a["href"])
            if full not in links:
                links.append(full)
        nxt = soup.find("a", string=re.compile("Next"))
        url = urljoin(SITE, nxt["href"]) if nxt else None
    return links, home


def expected_count(home):
    """The homepage says 'Today we proudly serve 35 communities'. Use it as a cross-check."""
    m = re.search(r"serve (\d+) communities", home.get_text(" "))
    return int(m.group(1)) if m else None


def parse_community(url):
    """Read one community page: the <dl class="detail"> holds Address, Care Offerings, Phone."""
    soup = get_soup(url)
    fields = {}
    for dt in soup.select("dl.detail dt"):
        fields[dt.get_text(strip=True)] = dt.find_next_sibling("dd")

    # Address is two lines: "1800 N Blanchard St" <br> "Findlay, OH 45840"
    street, city_line = list(fields["Address"].stripped_strings)[:2]
    m = re.match(r"(.+),\s*([A-Z]{2})\s+(\d{5})", city_line)
    if not m:
        raise ValueError(f"Unexpected address format on {url}: {city_line!r}")
    city, state, zip_code = m.groups()

    care = [b.get_text(strip=True) for b in fields["Care Offerings"].select(".badge")]
    phone = fields["Phone"].get_text(strip=True) if "Phone" in fields else ""

    return {
        "name": soup.h1.get_text(strip=True),
        "street": street,
        "city": city,
        "state": state,
        "zip": zip_code,
        "care_offerings": care,
        "phone": phone,
        "url": url,
    }


def main():
    links, home = community_links()
    locations = [parse_community(u) for u in links]

    # Stop before saving if the count is off. A short list would make real communities
    # look "no longer on the website" and the matcher would propose wrong changes.
    expected = expected_count(home)
    if expected and expected != len(locations):
        sys.exit(f"STOP: homepage says {expected} communities, scraped {len(locations)}. "
                 "Nothing saved. Check the site before rerunning.")

    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(locations, indent=2))
    print(f"Scraped {len(locations)} locations -> {OUT}")


if __name__ == "__main__":
    main()
