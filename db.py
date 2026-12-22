"""SQLite storage: one row per video, plus a daily snapshot of each video's stats."""
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).with_name("ig_analytics.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS media (
    id TEXT PRIMARY KEY,
    caption TEXT,
    media_type TEXT,
    product_type TEXT,
    posted_at TEXT,
    permalink TEXT,
    thumbnail_url TEXT,
    is_trial INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS media_snapshots (
    media_id TEXT,
    captured_date TEXT,
    views INTEGER, reach INTEGER, likes INTEGER, comments INTEGER,
    shares INTEGER, saved INTEGER, total_interactions INTEGER, reposts INTEGER,
    avg_watch_ms REAL, total_watch_ms REAL, skip_rate REAL,
    PRIMARY KEY (media_id, captured_date)
);
CREATE TABLE IF NOT EXISTS media_timed (
    media_id TEXT,
    captured_at TEXT,
    views INTEGER, reach INTEGER, likes INTEGER, comments INTEGER,
    shares INTEGER, saved INTEGER, total_interactions INTEGER, reposts INTEGER,
    avg_watch_ms REAL, total_watch_ms REAL, skip_rate REAL,
    PRIMARY KEY (media_id, captured_at)
);
CREATE TABLE IF NOT EXISTS account_snapshots (
    captured_date TEXT PRIMARY KEY,
    username TEXT, followers INTEGER, following INTEGER, media_count INTEGER
);
CREATE TABLE IF NOT EXISTS account_daily (
    captured_date TEXT PRIMARY KEY,
    reach INTEGER, views INTEGER, accounts_engaged INTEGER, total_interactions INTEGER
);
CREATE TABLE IF NOT EXISTS demographics (
    breakdown TEXT, label TEXT, value INTEGER, captured_date TEXT,
    PRIMARY KEY (breakdown, label)
);
CREATE TABLE IF NOT EXISTS demographics_monthly (
    month TEXT, audience TEXT, breakdown TEXT, label TEXT, value INTEGER,
    PRIMARY KEY (month, audience, breakdown, label)
);
CREATE TABLE IF NOT EXISTS stories (
    id TEXT PRIMARY KEY, media_type TEXT, posted_at TEXT, permalink TEXT, thumbnail_url TEXT, caption TEXT
);
CREATE TABLE IF NOT EXISTS story_stats (
    story_id TEXT PRIMARY KEY, captured_at TEXT,
    views INTEGER, reach INTEGER, replies INTEGER, shares INTEGER, total_interactions INTEGER,
    follows INTEGER, profile_visits INTEGER, navigation INTEGER,
    taps_forward INTEGER, taps_back INTEGER, exits INTEGER, swipe_forward INTEGER
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
"""


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(account_daily)")}
    for c in ("follows", "unfollows"):  # added after the first databases were made
        if c not in cols:
            conn.execute(f"ALTER TABLE account_daily ADD COLUMN {c} INTEGER")
    if "gone_on" not in {r[1] for r in conn.execute("PRAGMA table_info(media)")}:
        conn.execute("ALTER TABLE media ADD COLUMN gone_on TEXT")  # the day a post was first missing from Instagram
    if "shared_to_feed" not in {r[1] for r in conn.execute("PRAGMA table_info(media)")}:
        conn.execute("ALTER TABLE media ADD COLUMN shared_to_feed INTEGER")  # what Instagram says: 1, 0 or nothing
    return conn


def get_setting(conn, key, default=None):
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row[0] if row else default


def set_setting(conn, key, value):
    conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES (?, ?)", (key, str(value)))
    conn.commit()


def upsert_media(conn, m: dict):
    # Keep the user's manual trial-reel flag when updating.
    conn.execute(
        """INSERT INTO media(id, caption, media_type, product_type, posted_at, permalink, thumbnail_url, shared_to_feed)
           VALUES (?,?,?,?,?,?,?,?)
           ON CONFLICT(id) DO UPDATE SET caption=excluded.caption, media_type=excluded.media_type,
             product_type=excluded.product_type, permalink=excluded.permalink,
             thumbnail_url=excluded.thumbnail_url,
             shared_to_feed=COALESCE(excluded.shared_to_feed, media.shared_to_feed)""",
        (m["id"], m.get("caption"), m.get("media_type"), m.get("media_product_type"),
         m.get("timestamp"), m.get("permalink"),
         m.get("thumbnail_url") or (m.get("media_url") if m.get("media_type") != "VIDEO" else None),
         m.get("is_shared_to_feed")),
    )


def mark_gone(conn, listed: list[str], today: str) -> int:
    """Note which posts are no longer on Instagram (deleted or archived), so the pages leave them out.
    `listed` is every post Instagram lists now. A post that is back loses its mark. A list with less than
    half of the posts we know is a hiccup at Instagram, not a clean-up, and changes nothing."""
    listed = set(listed)
    conn.executemany("UPDATE media SET gone_on=NULL WHERE id=?", [(i,) for i in listed])
    here = {r[0] for r in conn.execute("SELECT id FROM media WHERE gone_on IS NULL")}
    gone = here - listed
    if len(listed) < len(here) / 2:
        return 0
    conn.executemany("UPDATE media SET gone_on=? WHERE id=?", [(today, i) for i in gone])
    return len(gone)


def _counts(ins: dict) -> tuple:
    return (ins.get("views"), ins.get("reach"), ins.get("likes"),
            ins.get("comments"), ins.get("shares"), ins.get("saved"),
            ins.get("total_interactions"), ins.get("reposts"),
            ins.get("ig_reels_avg_watch_time"), ins.get("ig_reels_video_view_total_time"),
            ins.get("reels_skip_rate"))


def upsert_snapshot(conn, media_id: str, date: str, ins: dict):
    conn.execute("INSERT OR REPLACE INTO media_snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                 (media_id, date, *_counts(ins)))


MARKS = {"h24": 24, "week": 168}  # hours after posting
EXACT, CLOSE = 1 / 24, .15        # how far off a count may be: 1 hour and 3.6 hours at the 24-hour mark


def age_hours(posted_at: str, at: datetime) -> float:
    return (at - datetime.fromisoformat(posted_at.replace("+0000", "+00:00"))).total_seconds() / 3600


def timed(conn, media_id: str) -> list[tuple[float, sqlite3.Row]]:
    """The timed counts of one post as (hours after posting, row), oldest first."""
    cur = conn.cursor()
    cur.row_factory = sqlite3.Row
    return [(age_hours(r["posted_at"], datetime.fromisoformat(r["captured_at"])), r) for r in cur.execute(
        "SELECT t.*, m.posted_at FROM media_timed t JOIN media m ON m.id = t.media_id WHERE t.media_id=? "
        "ORDER BY t.captured_at", (media_id,))]


def save_timed(conn, media_id: str, at: datetime, ins: dict):
    """Keep a count with the moment it was taken, for the "first 24 hours" and "first week" numbers.
    Only the last count before each mark and the first one after it are kept."""
    if ins.get("views") is None:
        return
    conn.execute("INSERT OR REPLACE INTO media_timed VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                 (media_id, at.astimezone(timezone.utc).isoformat(timespec="seconds"), *_counts(ins)))
    rows, keep = timed(conn, media_id), set()
    for hours in MARKS.values():
        keep.update(r["captured_at"] for _, r in [x for x in rows if x[0] <= hours][-1:])
        keep.update(r["captured_at"] for _, r in [x for x in rows if x[0] >= hours][:1])
    conn.executemany("DELETE FROM media_timed WHERE media_id=? AND captured_at=?",
                     [(media_id, r["captured_at"]) for _, r in rows if r["captured_at"] not in keep])


def upsert_account(conn, date: str, me: dict):
    conn.execute(
        "INSERT OR REPLACE INTO account_snapshots VALUES (?,?,?,?,?)",
        (date, me.get("username"), me.get("followers_count"), me.get("follows_count"),
         me.get("media_count")),
    )


def set_trial(conn, media_id: str, is_trial: bool):
    conn.execute("UPDATE media SET is_trial=? WHERE id=?", (1 if is_trial else 0, media_id))
    conn.commit()


def upsert_account_daily(conn, date: str, d: dict):
    if not d:
        return
    conn.execute(
        "INSERT OR REPLACE INTO account_daily(captured_date, reach, views, accounts_engaged, total_interactions, "
        "follows, unfollows) VALUES (?,?,?,?,?,?,?)",
        (date, d.get("reach"), d.get("views"), d.get("accounts_engaged"), d.get("total_interactions"),
         d.get("follows"), d.get("unfollows")),
    )


def replace_demographics(conn, date: str, demo: dict):
    for breakdown, rows in demo.items():
        if not rows:
            continue
        conn.execute("DELETE FROM demographics WHERE breakdown=?", (breakdown,))
        conn.executemany(
            "INSERT INTO demographics VALUES (?,?,?,?)",
            [(breakdown, k, int(v), date) for k, v in rows.items()],
        )


def save_profile(conn, me: dict):
    for k in ("username", "name", "biography", "profile_picture_url"):
        if me.get(k):
            set_setting(conn, f"profile_{k}", me[k])


def media_kind(media_type, product_type) -> str:
    """'reel' for reels and videos, 'post' for photos and carousels."""
    return "reel" if product_type == "REELS" or media_type == "VIDEO" else "post"


def save_monthly_demographics(conn, month: str, audience: str, demo: dict):
    """Keep one audience breakdown per calendar month (the latest sync in that month wins)."""
    for breakdown, rows in demo.items():
        if not rows:
            continue
        conn.execute("DELETE FROM demographics_monthly WHERE month=? AND audience=? AND breakdown=?",
                     (month, audience, breakdown))
        conn.executemany("INSERT INTO demographics_monthly VALUES (?,?,?,?,?)",
                         [(month, audience, breakdown, k, int(v)) for k, v in rows.items()])


STORY_COLS = ["views", "reach", "replies", "shares", "total_interactions", "follows", "profile_visits",
              "navigation", "taps_forward", "taps_back", "exits", "swipe_forward"]


def upsert_story(conn, s: dict, captured_at: str, ins: dict):
    """Stories keep one row of stats: the latest capture before they expire. A failed capture never wipes a good one."""
    thumb = s.get("thumbnail_url") or (s.get("media_url") if s.get("media_type") == "IMAGE" else None)
    conn.execute("""INSERT INTO stories(id, media_type, posted_at, permalink, thumbnail_url, caption) VALUES (?,?,?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET thumbnail_url=COALESCE(excluded.thumbnail_url, stories.thumbnail_url),
                    permalink=COALESCE(excluded.permalink, stories.permalink)""",
                 (s["id"], s.get("media_type"), s.get("timestamp"), s.get("permalink"), thumb, s.get("caption")))
    vals = [ins.get(c) for c in STORY_COLS]
    if all(v is None for v in vals):
        return
    sets = ", ".join(f"{c}=COALESCE(excluded.{c}, story_stats.{c})" for c in STORY_COLS)
    conn.execute(f"""INSERT INTO story_stats(story_id, captured_at, {", ".join(STORY_COLS)})
                     VALUES (?, ?, {", ".join("?" * len(STORY_COLS))})
                     ON CONFLICT(story_id) DO UPDATE SET captured_at=excluded.captured_at, {sets}""",
                 [s["id"], captured_at, *vals])
