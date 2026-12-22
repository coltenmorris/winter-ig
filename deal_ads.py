"""Which reels are ads, as confirmed on the (locked) deal pages.

The deals site publishes the reel ids and brand names, nothing else. This saves them to
deal_ads.json, which flags.py puts on top of the tags in flags.json. No Instagram calls.
"""
import json
import re

import requests

from flags import DEAL_ADS_PATH

URL = "https://raw.githubusercontent.com/coltenmorris/sponsor-tracker/main/docs/ads.json"


def tidy(data) -> dict:
    ok = lambda i: bool(re.fullmatch(r"\d{5,30}", str(i)))
    return {"ads": {str(i): str(b)[:60] for i, b in sorted(data["ads"].items()) if ok(i)},
            "not_ads": sorted(str(i) for i in data["not_ads"] if ok(i))}


def pull() -> str:
    try:
        r = requests.get(URL, timeout=20)
        if r.status_code == 404:
            return "No ads confirmed on the deal pages yet."
        r.raise_for_status()
        text = json.dumps(tidy(r.json()), indent=2, ensure_ascii=False) + "\n"
    except Exception as e:  # keep the last good copy; the next run tries again
        return f"Could not read the ads from the deal pages ({type(e).__name__}); keeping the last copy."
    if DEAL_ADS_PATH.exists() and DEAL_ADS_PATH.read_text() == text:
        return "Ads from the deal pages: no change."
    DEAL_ADS_PATH.write_text(text)
    return "Ads from the deal pages: updated."


if __name__ == "__main__":
    print(pull())
