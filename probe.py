"""Temporary: are the reels that left Instagram's list really gone? Reads only, prints counts and dates."""
import json, os, sqlite3
from concurrent.futures import ThreadPoolExecutor
from ig_client import InstagramClient, InstagramError

c = InstagramClient(os.environ["IG_ACCESS_TOKEN"])
c.connect()
db = sqlite3.connect("ig_analytics.db")


def ask(path, **params):
    try:
        return c._get(path, params), None
    except InstagramError as e:
        return None, str(e).replace(c.token, "***")[:170]


def look(row):
    i, posted, link = row
    r, err = ask(i, fields="id,timestamp,is_shared_to_feed,media_product_type,like_count,permalink")
    v, verr = ask(f"{i}/insights", metric="views,reach")
    views = [x["values"][0]["value"] for x in v["data"]] if v and v.get("data") else verr
    o, oerr = ask("instagram_oembed", url=link)
    return posted[:16], ({k: r.get(k) for k in ("timestamp", "is_shared_to_feed", "like_count")} if r else err), views, "public" if o else oerr


gone = db.execute("SELECT id, posted_at, permalink FROM media WHERE gone_on IS NOT NULL ORDER BY posted_at").fetchall()
some = db.execute("SELECT id, posted_at, permalink FROM media WHERE gone_on IS NULL AND posted_at > '2026-10-24' ORDER BY posted_at DESC LIMIT 6").fetchall()
with ThreadPoolExecutor(5) as pool:
    print("left the list:")
    for x in pool.map(look, gone): print("  ", *x, sep=" | ")
    print("still listed:")
    for x in pool.map(look, some): print("  ", *x, sep=" | ")

names = ("is_trial_reels trial_reel trial_reel_status trial_status trial trial_info trial_params is_trial is_trial_reel is_trial_media trial_details "
         "graduation_strategy graduation_status shared_to_feed is_published published is_on_profile is_profile_grid is_hidden_from_profile hidden_from_profile "
         "is_hidden pinned is_pinned audience audience_type media_audience distribution visibility status privacy publish_state published_at shared_at graduated "
         "is_graduated profile_grid show_on_profile share_to_feed media_status is_ai_generated has_audio edited is_crossposted is_collab is_reel_trial "
         "saved_count follower_views shares_count reposts_count total_views is_paid_partnership branded_content sponsor_tags").split()
with ThreadPoolExecutor(6) as pool:
    got = list(pool.map(lambda n: ask(some[0][0], fields=f"id,{n}"), names))
print("names Instagram knows:", {n: ("empty" if n not in r else str(r[n])[:50]) for n, (r, e) in zip(names, got) if r})
print("other answers:", {n: e for n, (r, e) in zip(names, got) if e and "nonexisting" not in e})
for edge in ("tags", "collaboration_invites"):
    r, err = ask(f"{c.uid}/{edge}", limit=50, **({"fields": "id,timestamp,media_product_type"} if edge == "tags" else {}))
    print(edge, len(r["data"]) if r else err, sorted(x.get("timestamp", "")[:10] for x in (r or {}).get("data", [])))
