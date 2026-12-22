"""Temporary: which detail tells a trial reel from a post on the profile? Reads only, prints counts and dates."""
import collections, json, os
from ig_client import InstagramClient, InstagramError

c = InstagramClient(os.environ["IG_ACCESS_TOKEN"])
print("reads through", c.connect().split("//")[1])
me = c.me()
items = c.list_media()
day = {m["id"]: m["timestamp"][:10] for m in items}
link = {(m.get("permalink") or "").rstrip("/").split("/")[-1]: m["id"] for m in items}
print("on the profile:", me.get("media_count"), "| listed:", len(items))


def short(e):
    return str(e).replace(c.token, "***")[:230]


def every(fields):
    page, out = c._get(f"{c.uid}/media", {"fields": f"id,{fields}", "limit": 50}), []
    while True:
        out += page.get("data", [])
        after = page.get("paging", {}).get("cursors", {}).get("after")
        if not page.get("paging", {}).get("next") or not after:
            return out
        page = c._get(f"{c.uid}/media", {"fields": f"id,{fields}", "limit": 50, "after": after})


for f in ["is_shared_to_feed", "boost_eligibility_info", "is_comment_enabled", "collaborators", "trial_params", "is_trial",
          "is_trial_reel", "graduation_strategy", "visibility", "audience", "status", "view_count", "reposts_count",
          "saved_count", "shares_count", "follower_views"]:
    try:
        got = every(f)
        vals = collections.Counter(json.dumps(x.get(f), sort_keys=True)[:140] for x in got)
        print(f"{f}: {len(vals)} different", dict(vals.most_common(6)) if len(vals) <= 12 else f"(missing on {vals.get('null', 0)})")
        if 1 < len(vals) <= 12:
            for v in vals:
                print("   ", v[:60], sorted(day[x["id"]] for x in got if json.dumps(x.get(f), sort_keys=True)[:140] == v))
    except InstagramError as e:
        print(f"{f}: refused: {short(e)}")

try:
    seen, after = [], ""
    while True:
        r = c._get(c.uid, {"fields": f"business_discovery.username({me['username']}){{media_count,media.limit(50){after}{{id,permalink,timestamp,media_product_type}}}}"})
        bd = r["business_discovery"]
        seen += bd["media"]["data"]
        nxt = bd["media"].get("paging", {}).get("cursors", {}).get("after")
        if not nxt or not bd["media"]["data"]:
            break
        after = f".after({nxt})"
    ids = {x["id"] for x in seen}
    codes = {(x.get("permalink") or "").rstrip("/").split("/")[-1] for x in seen}
    print("seen from outside: count", bd.get("media_count"), "listed", len(seen), "| same id:", len(ids & set(day)),
          "| same link:", len(codes & set(link)), "| not in our list:", len(codes - set(link)))
    print("   dates seen:", sorted(x["timestamp"][:10] for x in seen))
    print("   dates only we list:", sorted(day[i] for k, i in link.items() if k not in codes))
except (InstagramError, KeyError) as e:
    print("seen from outside: refused:", short(e))

one = next(m["id"] for m in items if m.get("media_product_type") == "REELS")
for metric in ("views", "reach"):
    for b in ("follow_type", "follower_type", "media_product_type"):
        try:
            r = c._get(f"{one}/insights", {"metric": metric, "breakdown": b, "metric_type": "total_value"})
            print(metric, b, "->", json.dumps(r["data"][0].get("total_value") or r["data"][0].get("values"))[:200])
        except (InstagramError, KeyError, IndexError) as e:
            print(metric, b, "refused:", short(e))
