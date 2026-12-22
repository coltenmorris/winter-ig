"""Temporary: which detail tells a trial reel from a post on the profile? Reads only, prints counts and dates."""
import collections, json, os
from concurrent.futures import ThreadPoolExecutor
from ig_client import InstagramClient, InstagramError

c = InstagramClient(os.environ["IG_ACCESS_TOKEN"])
c.connect()


def short(e):
    return str(e).replace(c.token, "***")[:200]


def ask(path, **params):
    try:
        return c._get(path, params), None
    except InstagramError as e:
        return None, short(e)


items, after = [], None
while True:
    page, err = ask(f"{c.uid}/media", fields="id,timestamp,is_shared_to_feed,media_product_type", limit=50, **({"after": after} if after else {}))
    items += page["data"]
    after = page.get("paging", {}).get("cursors", {}).get("after")
    if not page.get("paging", {}).get("next"):
        break
day = {m["id"]: m["timestamp"][:10] for m in items}
kind = {m["id"]: {True: "feed", False: "notfeed"}.get(m.get("is_shared_to_feed"), "post") for m in items}
stamps = [m["timestamp"] for m in items]
print("out of order in the list:", [(stamps[i][:16], stamps[i + 1][:16], kind[items[i + 1]["id"]]) for i in range(len(stamps) - 1) if stamps[i + 1] > stamps[i]])

reels = [m["id"] for m in items if m.get("media_product_type") == "REELS"]
sample = next(i for i in reels if kind[i] == "feed")
r, err = ask(sample, metadata=1)
meta = (r or {}).get("metadata") or {}
print("details Instagram knows:", [f["name"] for f in meta.get("fields", [])] or err or "no list", "| lists:", sorted(meta.get("connections", {})))
guess = ("is_trial_reels trial_reel trial_reel_status trial_status trial is_trial_media shared_to_feed is_published published is_on_profile "
         "is_profile_grid is_hidden_from_profile hidden_from_profile is_hidden pinned is_pinned is_pinned_to_profile audience_type media_audience "
         "distribution distribution_type visibility_status privacy privacy_type share_state publish_state published_at shared_at graduated graduated_at "
         "is_graduated profile_grid show_on_profile share_to_feed media_status is_eligible_to_share boost_ads_list copyright_check_information "
         "is_ai_generated children has_audio location edited is_edited is_crossposted is_collab user_tags product_tags").split()
for i in (sample, next(i for i in reels if kind[i] == "notfeed")):
    r, err = ask(i, fields="id," + ",".join(guess))
    print("guessed names that came back:", {k: (v if len(str(v)) < 60 else "...") for k, v in (r or {}).items() if k != "id"} or err or "none")

METRICS = ("views reach likes comments shares saved total_interactions reposts follows profile_visits profile_activity crossposted_views "
           "facebook_views ig_reels_avg_watch_time ig_reels_video_view_total_time reels_skip_rate total_views profile_views "
           "ig_reels_aggregated_all_plays_count clips_replays_count plays impressions").split()
jobs = [(m, b) for m in METRICS for b in (None, "follow_type", "surface_type", "action_type")]


def one(media, m, b):
    r, err = ask(f"{media}/insights", metric=m, **({"breakdown": b, "metric_type": "total_value"} if b else {}))
    if err:
        return None, err
    try:
        d = r["data"][0]
        return (d["total_value"] if b else (d.get("values") or [d.get("total_value")])[0]), None
    except (KeyError, IndexError):
        return None, "empty"


with ThreadPoolExecutor(6) as pool:
    got = list(pool.map(lambda j: one(sample, *j), jobs))
works = []
for (m, b), (v, err) in zip(jobs, got):
    if err is None:
        works.append((m, b))
        if b or m in ("follows", "profile_visits", "profile_activity", "crossposted_views", "facebook_views", "total_views", "profile_views"):
            print("  works:", m, b, json.dumps(v)[:220])
    elif not b and "one of the following" not in err:
        print("  no:", m, err[:160])
extra = [(m, b) for m, b in works if b or m in ("follows", "profile_visits", "profile_activity", "crossposted_views", "facebook_views", "total_views")]
for m, b in extra:
    with ThreadPoolExecutor(6) as pool:
        vals = dict(zip(reels, pool.map(lambda i: one(i, m, b)[0], reels)))
    for k in ("feed", "notfeed"):
        rows = sorted((day[i], json.dumps(vals[i], sort_keys=True).replace('"', "")[:150] if b else str((vals[i] or {}).get("value"))) for i in reels if kind[i] == k)
        print(f"{m} {b or ''} {k}:", rows if len(str(rows)) < 6000 else str(rows)[:6000])
