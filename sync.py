"""Pull the latest stats from Instagram into the local database.

Run it once a day (see README for scheduling):
    python sync.py          # real sync using IG_ACCESS_TOKEN from .env
    python sync.py --demo   # fill the database with fake data to preview the dashboard
"""
import argparse
import os
import random
import re
import subprocess
from pathlib import Path
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

import db
import pictures
from ig_client import InstagramClient, InstagramError

load_dotenv()
REFRESH_EVERY_DAYS = 7


TOKEN_FILE = Path(__file__).with_name(".token")  # gitignored; never stored in the database


def clean_token(raw: str) -> str:
    """Forgive common paste mistakes: spaces, line breaks, quotes, or a 'NAME=' prefix."""
    tok = "".join(raw.split())
    for prefix in ("IG_ACCESS_TOKEN=", "access_token=", "Bearer"):
        if tok.startswith(prefix):
            tok = tok[len(prefix):]
    return tok.strip("\"'")


def describe_token(tok: str) -> str:
    """Safe hint for debugging: never prints the token itself."""
    if not tok:
        return "No token found. Check the secret is named exactly IG_ACCESS_TOKEN."
    hint = f"Token is {len(tok)} characters and starts with '{tok[:3]}'."
    if len(tok) < 60:
        hint += " That's shorter than expected; part of it may be missing."
    return hint


def get_token(conn=None) -> str:
    # A refreshed token saved locally wins over the one in .env / GitHub secret.
    if TOKEN_FILE.exists():
        return clean_token(TOKEN_FILE.read_text())
    return clean_token(os.getenv("IG_ACCESS_TOKEN", ""))


def instagram(conn) -> InstagramClient:
    """A client for the saved token, told which account was read last: not every token can look that up."""
    return InstagramClient(get_token(conn), account=db.get_setting(conn, "account_id"))


def save_token(new: str, log=print):
    """Store a refreshed token. In GitHub Actions, update the repo secret if GH_PAT is set."""
    if os.getenv("GITHUB_ACTIONS"):
        if os.getenv("GH_PAT"):
            r = subprocess.run(
                ["gh", "secret", "set", "IG_ACCESS_TOKEN", "--repo", os.environ["GITHUB_REPOSITORY"]],
                input=new, text=True, capture_output=True, env={**os.environ, "GH_TOKEN": os.environ["GH_PAT"]},
            )
            log("Token refreshed and IG_ACCESS_TOKEN secret updated." if r.returncode == 0 else f"Could not update secret: {r.stderr.strip()}")
        else:
            log("Token refreshed but not saved (no GH_PAT secret). Replace IG_ACCESS_TOKEN within 60 days.")
    else:
        TOKEN_FILE.write_text(new)
        log("Access token refreshed for another 60 days.")


def maybe_refresh(conn, client: InstagramClient, log=print):
    last = db.get_setting(conn, "token_refreshed_at")
    if last is None:
        # First run: start the clock; Instagram requires the token to be 24h old before refresh.
        db.set_setting(conn, "token_refreshed_at", datetime.now(timezone.utc).isoformat())
        return
    if datetime.now(timezone.utc) - datetime.fromisoformat(last) < timedelta(days=REFRESH_EVERY_DAYS):
        return
    try:
        save_token(client.refresh_token(), log)
        db.set_setting(conn, "token_refreshed_at", datetime.now(timezone.utc).isoformat())
    except InstagramError as e:
        log(f"Token refresh skipped: {e}")


def run_sync(log=print, include_photos: bool = True) -> int:
    conn = db.connect()
    client = instagram(conn)
    today = date.today().isoformat()

    me = client.me()
    if client.uid != "me":
        db.set_setting(conn, "account_id", client.uid)
    db.upsert_account(conn, today, me)
    db.save_profile(conn, me)
    refresh_daily(conn, client, log)
    # Views in the last 30 and 90 full days and since the account was made, for the media kit's switch
    for key, days in (("views_30d", 30), ("views_90d", 90), ("views_all", (date.today() - account_created_date()).days)):
        try:
            db.set_setting(conn, key, client.account_total("views", days))
        except (InstagramError, KeyError, IndexError) as e:
            log(f"Could not get {key}: {e}")
    this_month = date.today().strftime("%Y-%m")
    last_month = (date.today().replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    followers_demo = client.demographics()
    note_demo_refresh(conn, this_month, "followers", followers_demo)
    db.replace_demographics(conn, today, followers_demo)
    db.save_monthly_demographics(conn, this_month, "followers", followers_demo)
    # Viewers (accounts reached) and engaged accounts, this month, stored as "viewers:age" etc.
    for prefix, metric in (("viewers", "reached_audience_demographics"), ("engaged", "engaged_audience_demographics")):
        cur = client.demographics(metric)
        note_demo_refresh(conn, this_month, prefix, cur)
        db.replace_demographics(conn, today, {f"{prefix}:{k}": v for k, v in cur.items()})
        db.save_monthly_demographics(conn, this_month, prefix, cur)
        # Last month's final numbers, if Instagram still offers that timeframe
        prev = client.demographics(metric, "prev_month")
        if prev:
            db.save_monthly_demographics(conn, last_month, prefix, prev)
    log(f"Connected as @{me.get('username')} ({me.get('followers_count')} followers) via {me.get('api')}")

    media = client.list_media()
    videos = [m for m in media if include_photos or m.get("media_type") == "VIDEO"]
    n_reels = sum(1 for m in media if db.media_kind(m.get("media_type"), m.get("media_product_type")) == "reel")
    log(f"Found {n_reels} reels and {len(media) - n_reels} photo/carousel posts. Pulling insights...")

    for i, m in enumerate(videos, 1):
        db.upsert_media(conn, m)
        is_reel = db.media_kind(m.get("media_type"), m.get("media_product_type")) == "reel" \
            and m.get("media_product_type", "REELS") == "REELS"
        ins = client.media_insights(m["id"], is_reel)
        # Fallback to the basic counts if insights were empty (e.g. very new post).
        ins.setdefault("likes", m.get("like_count"))
        ins.setdefault("comments", m.get("comments_count"))
        db.upsert_snapshot(conn, m["id"], today, ins)
        now = datetime.now(timezone.utc)
        if db.age_hours(m["timestamp"], now) <= 2 * db.MARKS["week"]:
            db.save_timed(conn, m["id"], now, ins)
        if i % 10 == 0:
            log(f"  {i}/{len(videos)}")
    gone = db.mark_gone(conn, [m["id"] for m in media], today)
    if gone:
        log(f"{gone} post{' is' if gone == 1 else 's are'} no longer on Instagram, so the pages leave {'it' if gone == 1 else 'them'} out.")
    conn.commit()
    if videos and client.insight_errors and len(client.insight_errors) >= len(videos):
        log("WARNING: Instagram returned no views/reach/watch-time insights. Only likes and comments were saved.")
        log("  First error: " + client.insight_errors[0])
        rep = client.permission_report()
        if rep:
            log("  " + rep)
        log("  Fix: generate a new token with the instagram_manage_insights permission and update IG_ACCESS_TOKEN.")
    sync_stories(conn, client, log)
    maybe_refresh(conn, client, log)
    save_covers(conn, log)
    log("Sync complete.")
    return len(videos)


def save_covers(conn, log=print):
    """Copies of every cover and of the profile picture. Most are there already, so this only fetches new and changed ones."""
    posts = conn.execute("SELECT id, thumbnail_url FROM media WHERE gone_on IS NULL ORDER BY posted_at DESC").fetchall()
    wanted = [("profile", db.get_setting(conn, "profile_profile_picture_url"), pictures.PROFILE_WIDTH),
              *((i, url, pictures.COVER_WIDTH) for i, url in posts)]
    saved = failed = 0
    for item, url, width in wanted:
        try:
            if pictures.save_cover(item, url, width):
                saved, failed = saved + 1, 0
        except Exception as e:  # the numbers matter more than a picture
            failed += 1
            if failed == 1:
                log(f"Could not save a reel cover ({type(e).__name__}); the next run tries again.")
            if failed == 3:  # in a row: the picture servers are not answering
                break
    pictures.drop_covers({item for item, *_ in wanted})
    if saved:
        log(f"Saved {saved} new cover{'' if saved == 1 else 's'}.")


def refresh_daily(conn, client: InstagramClient, log=print):
    """Save each day's account totals: the last 3 days again (Instagram keeps adjusting them), any of
    the last 45 days a sync missed, and days still waiting to be corrected. Days saved before
    December 21, 2026 included the following day's numbers too, so each is read once more."""
    today = date.today()
    have = {r[0] for r in conn.execute("SELECT captured_date FROM account_daily")}
    raw = db.get_setting(conn, "daily_recheck")
    recheck = have if raw is None else set(filter(None, raw.split(",")))
    recent = {(today - timedelta(days=b)).isoformat() for b in range(1, 4)}
    missing = {(today - timedelta(days=b)).isoformat() for b in range(1, 46)} - have
    failed = set()
    for d in sorted((recheck | recent | missing) - {today.isoformat()}):
        got = client.account_day(date.fromisoformat(d))
        if all(got.get(k) is not None for k in ("views", "reach", "total_interactions")):
            db.upsert_account_daily(conn, d, got)
        elif d in recheck:
            failed.add(d)  # keep what is saved and try again next time
    db.set_setting(conn, "daily_recheck", ",".join(sorted(failed)))
    if recheck:
        log(f"Read {len(recheck) - len(failed)} of {len(recheck)} earlier days again.")


def account_created_date() -> date:
    """ACCOUNT_CREATED like 'June 15th, 2026' (defaults to that)."""
    raw = re.sub(r"(\d)(st|nd|rd|th)", r"\1", os.getenv("ACCOUNT_CREATED") or "June 15th, 2026")
    try:
        return datetime.strptime(raw.strip(), "%B %d, %Y").date()
    except ValueError:
        return date(2026, 6, 15)


def note_demo_refresh(conn, month: str, audience: str, new: dict):
    """Instagram recalculates audience breakdowns on its own schedule. Record when the numbers actually change."""
    if not new.get("gender"):
        return
    old = dict(conn.execute("SELECT label, value FROM demographics_monthly WHERE month=? AND audience=? AND breakdown='gender'",
                            (month, audience)).fetchall())
    if old != {k: int(v) for k, v in new["gender"].items()}:
        db.set_setting(conn, f"demo_refreshed_{audience}",
                       datetime.now(ZoneInfo("America/Los_Angeles")).strftime("%Y-%m-%d"))


def sync_stories(conn=None, client: InstagramClient | None = None, log=print) -> int:
    """Save stats for stories that are live right now. Instagram drops them 24 hours after posting,
    so a separate hourly job runs this to catch each story's final numbers."""
    conn = conn or db.connect()
    client = client or instagram(conn)
    try:
        stories = client.list_stories()
    except InstagramError as e:
        log(f"Could not list stories: {e}")
        return 0
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    for s in stories:
        db.upsert_story(conn, s, now, client.story_insights(s["id"]))
    conn.commit()
    for i, url in conn.execute("SELECT id, thumbnail_url FROM stories").fetchall():
        try:
            pictures.save(i, url)
        except Exception as e:  # the numbers matter more than a picture
            log(f"Could not save a story picture ({type(e).__name__}); the next run tries again.")
    log(f"Saved stats for {len(stories)} live stor{'y' if len(stories) == 1 else 'ies'}.")
    return len(stories)


def sync_marks(conn, client: InstagramClient, log=print) -> int:
    """Count the reels that are 24 hours or 7 days old right now, once per mark. The full syncs are hours
    apart; the story job runs more often, so it can catch those moments."""
    now, n = datetime.now(timezone.utc), 0
    for i, posted, media_type, product in conn.execute(
            "SELECT id, posted_at, media_type, product_type FROM media WHERE gone_on IS NULL").fetchall():
        age = db.age_hours(posted, now)
        for hours in db.MARKS.values():
            first, last = hours * (1 - db.EXACT), hours * (1 + db.CLOSE)
            if first <= age <= last and not any(a >= first for a, _ in db.timed(conn, i)):
                db.save_timed(conn, i, datetime.now(timezone.utc),
                              client.media_insights(i, db.media_kind(media_type, product) == "reel"))
                n += 1
    conn.commit()
    if n:
        log(f"Counted {n} reel{'' if n == 1 else 's'} at 24 hours or 7 days old.")
    return n


def seed_demo(days: int = 75, n_videos: int = 28):
    """Fake data so you can see the dashboard before connecting a real account."""
    conn = db.connect()
    rng = random.Random(7)
    start = date.today() - timedelta(days=days)
    ideas = [
        ("Sub-5 mile attempt #running #mile", 2.2), ("What I eat before a race #runnerfood", 1.4),
        ("Track workout breakdown #trackworkout #running", 1.6), ("Shoe review: daily trainers #runningshoes", 1.1),
        ("Morning long run vlog #longrun", 0.9), ("D1 cross country memories #xc #ncaa", 1.8),
        ("Recovery routine #recovery", 0.8), ("Race day POV #raceday #running", 2.5),
        ("Easy run pace explained #runningtips", 1.3), ("Gym session for runners #strength", 0.9),
        ("Trail run sunrise #trailrunning", 1.0), ("Q&A: how I got faster #runningtips", 1.5),
    ]
    for v in range(n_videos):
        posted = start + timedelta(days=int(v * (days - 3) / n_videos) + rng.randint(0, 2))
        hour = rng.choice([7, 8, 12, 17, 18, 19, 20, 21])
        cap, boost = ideas[v % len(ideas)]
        mid = f"demo_{v}"
        db.upsert_media(conn, {
            "id": mid, "caption": cap, "media_type": "VIDEO", "media_product_type": "REELS",
            "timestamp": (datetime(posted.year, posted.month, posted.day, hour) + timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%S+0000"),
            "permalink": "https://www.instagram.com/", "thumbnail_url": None,
        })
        if v % 6 == 4:
            db.set_trial(conn, mid, True)
        ceiling = rng.uniform(1500, 9000) * boost * (1.4 if hour >= 17 else 1.0) * (1 + v / n_videos)
        d = posted
        while d <= date.today():
            age = (d - posted).days + 1
            views = int(ceiling * (1 - 0.55 ** age))
            likes = int(views * rng.uniform(0.05, 0.1))
            db.upsert_snapshot(conn, mid, d.isoformat(), {
                "views": views, "reach": int(views * 0.78), "likes": likes,
                "comments": int(likes * 0.07), "shares": int(likes * 0.15),
                "saved": int(likes * 0.12), "total_interactions": int(likes * 1.35),
                "ig_reels_avg_watch_time": rng.uniform(4000, 11000),
                "reels_skip_rate": rng.uniform(0.22, 0.55),
            })
            d += timedelta(days=1)
    followers = 2400
    for i in range(days + 1):
        d = start + timedelta(days=i)
        followers += rng.randint(3, 22)
        db.upsert_account(conn, d.isoformat(), {
            "username": "colten.runs", "followers_count": followers,
            "follows_count": 410, "media_count": 120 + i // 3,
        })
        db.upsert_account_daily(conn, d.isoformat(), {
            "reach": rng.randint(2500, 9000), "views": rng.randint(5000, 16000),
            "accounts_engaged": rng.randint(300, 900), "total_interactions": rng.randint(500, 1500),
        })
    db.replace_demographics(conn, date.today().isoformat(), {
        "age": {"13-17": 120, "18-24": 1210, "25-34": 980, "35-44": 410, "45-54": 160, "55-64": 60, "65+": 20},
        "gender": {"M": 1690, "F": 1210, "U": 60},
        "country": {"US": 2150, "CA": 180, "GB": 140, "AU": 95, "KE": 60, "MX": 45},
        "city": {"Minneapolis, Minnesota": 420, "Miami, Florida": 310, "Pittsburgh, Pennsylvania": 280,
                 "New York, New York": 190, "Chicago, Illinois": 150, "Los Angeles, California": 120},
    })
    db.save_profile(conn, {"username": "colten.runs", "name": "Colten Morris",
                           "biography": "D1 runner sharing training, racing and recovery."})
    conn.commit()
    print(f"Demo data written to {db.DB_PATH}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--demo", action="store_true", help="fill the database with fake data")
    p.add_argument("--stories-only", action="store_true", help="only save stats for live stories")
    p.add_argument("--videos-only", action="store_true", help="skip photo and carousel posts")
    a = p.parse_args()
    if a.demo:
        seed_demo()
    else:
        try:
            if a.stories_only:
                conn = db.connect()
                client = instagram(conn)
                sync_stories(conn, client)
                sync_marks(conn, client)
            else:
                run_sync(include_photos=not a.videos_only)
        except InstagramError as e:
            msg = f"Instagram error: {e}"
            if "token" in str(e).lower() or "oauth" in str(e).lower():
                msg += "\n" + describe_token(get_token())
            raise SystemExit(msg)
