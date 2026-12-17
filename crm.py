"""Small client for the CRM API. Every request carries the token from .env."""
import os
from pathlib import Path

import requests

BASE = "https://analyst-assessment-production.up.railway.app/api/v1"


def _load_token():
    """Read CRM_TOKEN from the environment, or from the local .env file (never committed)."""
    if os.environ.get("CRM_TOKEN"):
        return os.environ["CRM_TOKEN"]
    env = Path(__file__).parent / ".env"
    for line in env.read_text().splitlines():
        if line.startswith("CRM_TOKEN="):
            return line.split("=", 1)[1].strip()
    raise RuntimeError("CRM_TOKEN not set. Put CRM_TOKEN=... in .env")


TOKEN = _load_token()
SESSION = requests.Session()
SESSION.headers["Authorization"] = f"Bearer {TOKEN}"  # sent on every request


def browser_url(account_id):
    """Link to the account in the read-only CRM browser (to see a change land)."""
    return f"https://analyst-assessment-production.up.railway.app/crm/{TOKEN}/accounts/{account_id}"


def _check(resp):
    resp.raise_for_status()
    return resp.json()


def _all(path):
    """Page through a list endpoint until we have every record."""
    rows, page = [], 1
    while True:
        data = _check(SESSION.get(f"{BASE}/{path}", params={"page": page, "page_size": 50}, timeout=30))
        rows += data["data"]
        if len(rows) >= data["total"] or not data["data"]:
            return rows
        page += 1


def find_accounts(street, zip_code):
    data = _check(SESSION.get(f"{BASE}/accounts", params={"street": street, "zip": zip_code, "page_size": 50}, timeout=30))
    return data["data"]


def all_accounts():
    return _all("accounts")


def all_contacts():
    return _all("contacts")


def get_account(account_id):
    return _check(SESSION.get(f"{BASE}/accounts/{account_id}", timeout=30))


def update_account(account_id, fields):
    return _check(SESSION.patch(f"{BASE}/accounts/{account_id}", json=fields, timeout=30))


def create_account(fields):
    return _check(SESSION.post(f"{BASE}/accounts", json=fields, timeout=30))
