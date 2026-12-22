"""Manual tags (ads / sponsored posts, trial reels) kept in flags.json in the repo.

The stats database is rebuilt by the daily sync, so anything you tag by hand lives here instead.
When the app runs on Streamlit Cloud, saving also commits flags.json back to GitHub so the tag
survives redeploys and shows up on the GitHub Pages site after its next rebuild.
"""
import base64
import json
import os
import re
from datetime import date
from pathlib import Path

import requests

FLAGS_PATH = Path(__file__).with_name("flags.json")
DEAL_ADS_PATH = Path(__file__).with_name("deal_ads.json")  # confirmed on the deal pages (deal_ads.py)
EMPTY = {"ads": {}, "trial": [], "on_profile": []}


def load_deal_ads() -> dict:
    try:
        data = json.loads(DEAL_ADS_PATH.read_text())
        return {"ads": dict(data["ads"]), "not_ads": list(data["not_ads"])}
    except (OSError, ValueError, KeyError, TypeError):
        return {"ads": {}, "not_ads": []}


def load_flags(with_deals: bool = True) -> dict:
    """All tags. What was confirmed on the deal pages wins; pass with_deals=False to get only the
    hand-made tags, which is what gets saved back."""
    data = _load_own()
    if with_deals:
        deals = load_deal_ads()
        for i, brand in deals["ads"].items():
            data["ads"][i] = {**data["ads"].get(i, {}), "brand": brand or data["ads"].get(i, {}).get("brand", "")}
        for i in deals["not_ads"]:
            data["ads"].pop(i, None)
    return data


def _load_own() -> dict:
    try:
        data = json.loads(FLAGS_PATH.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return json.loads(json.dumps(EMPTY))
    data.setdefault("ads", {})
    data.setdefault("trial", [])
    data.setdefault("on_profile", [])
    return data


def _secret(key: str) -> str:
    try:
        import streamlit as st
        if key in st.secrets:
            return str(st.secrets[key])
    except Exception:
        pass
    return os.getenv(key, "")


def save_flags(flags: dict, message: str) -> tuple[bool, str]:
    """Write flags.json locally and, if GITHUB_TOKEN is set, commit it to the repo.
    Returns (saved_to_github, note)."""
    text = json.dumps(flags, indent=2, sort_keys=True) + "\n"
    FLAGS_PATH.write_text(text)
    token = _secret("GITHUB_TOKEN")
    repo = _secret("GITHUB_REPO") or "coltenmorris/winter-ig"
    if not token:
        return False, ("Saved for now, but it will reset on the next redeploy. Add a GITHUB_TOKEN secret "
                       "in the app settings to keep tags permanently.")
    url = f"https://api.github.com/repos/{repo}/contents/flags.json"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    try:
        cur = requests.get(url, headers=headers, timeout=20)
        sha = cur.json().get("sha") if cur.status_code == 200 else None
        body = {"message": message, "content": base64.b64encode(text.encode()).decode(), "branch": "main"}
        if sha:
            body["sha"] = sha
        r = requests.put(url, headers=headers, json=body, timeout=20)
        if r.status_code in (200, 201):
            return True, "Saved."
        return False, f"Saved locally, but GitHub refused the update ({r.status_code}): {r.json().get('message', '')}"
    except requests.RequestException as e:
        return False, f"Saved locally, but couldn't reach GitHub: {e}"


def set_ad(flags: dict, media_id: str, is_ad: bool, brand: str = "") -> dict:
    if is_ad:
        prev = flags["ads"].get(media_id, {})
        flags["ads"][media_id] = {"brand": brand.strip(), "tagged": prev.get("tagged", date.today().isoformat())}
    else:
        flags["ads"].pop(media_id, None)
    return flags


def set_trial(flags: dict, media_id: str, is_trial: bool) -> dict:
    ids = set(flags["trial"])
    (ids.add if is_trial else ids.discard)(media_id)
    flags["trial"] = sorted(ids)
    return flags


def link_code(link: str) -> str:
    """The part of an Instagram link that names the post: "DRx1" in instagram.com/reel/DRx1/?igsh=..."""
    found = re.search(r"/(?:reels?|p)/([\w-]+)", link or "")
    return found[1] if found else ""


def is_trial(flags: dict, media_id: str, link: str, kind: str, shared_to_feed, saved=False) -> bool:
    """Whether a reel is only shown to people who don't follow the account. Instagram has no mark for that. It says
    whether a reel went to the feed, and trial reels never did. Nor did those shared with everyone later, so
    the links of these are listed by hand under "on_profile"."""
    if saved or media_id in flags["trial"]:
        return True
    return kind == "reel" and shared_to_feed == 0 and link_code(link) not in map(link_code, flags["on_profile"])


def ensure_tags(df, id_col: str | None = None):
    """Make sure a table has is_ad / brand / is_trial columns (ids in the index, or in id_col)."""
    if df is None or df.empty:
        for col, default in (("is_ad", 0), ("brand", ""), ("is_trial", 0)):
            if df is not None and col not in df:
                df[col] = default
        return df
    fl = load_flags()
    ids = df[id_col] if id_col else df.index.to_series(index=df.index)
    if "is_ad" not in df:
        df["is_ad"] = ids.isin(list(fl["ads"])).astype(int).values
    if "brand" not in df:
        df["brand"] = [fl["ads"].get(i, {}).get("brand", "") for i in ids]
    trial = ids.isin(fl["trial"]).astype(int).values
    df["is_trial"] = (df["is_trial"].fillna(0).astype(int).values | trial) if "is_trial" in df else trial
    df["brand"] = df["brand"].fillna("")
    return df
