"""Temporary and read-only: what the current Instagram key is, in yes/no and counts. Never prints the key, an ID or a name."""
import os
from datetime import datetime, timezone

import requests

KEY, BASE = "".join(os.environ["IG_ACCESS_TOKEN"].split()).strip("\"'"), "https://graph.facebook.com/v26.0/"


def get(path, **params):
    d = requests.get(BASE + path, params={**params, "access_token": KEY}, timeout=30).json()
    return {"failed": d["error"].get("code")} if "error" in d else d


def day(v):
    return "never" if v == 0 else datetime.fromtimestamp(v, timezone.utc).date().isoformat() if v else "not said"


def many(d):
    return f"error {d['failed']}" if "failed" in d else len(d.get("data", []))


d = get("debug_token", input_token=KEY).get("data", {})
scopes = set(d.get("scopes") or [])
print("kind:", d.get("type"), "| made:", day(d.get("issued_at")), "| ends:", day(d.get("expires_at")), "| data access ends:", day(d.get("data_access_expires_at")), "| permissions:", len(scopes))
print("has: basic", "instagram_basic" in scopes, "| insights", "instagram_manage_insights" in scopes, "| pages list", "pages_show_list" in scopes, "| portfolio", "business_management" in scopes)
known = {i for g in d.get("granular_scopes") or [] if g.get("scope") == "instagram_basic" for i in g.get("target_ids") or []}
print("accounts named in the key itself:", len(known))
pages = get("me/accounts", fields="instagram_business_account{id}")
print("Facebook Pages:", many(pages), "| with an Instagram account:", sum("instagram_business_account" in p for p in pages.get("data", [])))
biz = get("me/businesses", fields="id")
print("business portfolios:", many(biz))
for b in biz.get("data", []):
    print("  one portfolio: Instagram accounts owned:", many(get(b["id"] + "/owned_instagram_accounts")), "| linked:", many(get(b["id"] + "/instagram_accounts")), "| system users:", many(get(b["id"] + "/system_users")), "| apps owned:", many(get(b["id"] + "/owned_apps")))
print("shared with the key (Unified login's list):", many(get("me/assigned_instagram_accounts")))
app = get(str(d.get("app_id")), fields="id,owner_business") if d.get("app_id") else {}
print("the app belongs to a portfolio:", "cannot tell" if "failed" in app else "owner_business" in app)
