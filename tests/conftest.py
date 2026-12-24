"""Shared pieces for the tests: an empty database and a stand-in for Instagram. No test uses the internet."""
import io
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import build_site  # noqa: E402
import db  # noqa: E402
import flags  # noqa: E402
import pictures  # noqa: E402
import sync  # noqa: E402


@pytest.fixture(autouse=True)
def pacific(monkeypatch):
    """The sync runs on Pacific time, like in GitHub Actions."""
    monkeypatch.setenv("TZ", "America/Los_Angeles")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "ig.db")
    monkeypatch.setattr(pictures, "FOLDER", tmp_path / "docs" / "stories")
    monkeypatch.setattr(pictures, "COVERS", tmp_path / "docs" / "covers", raising=False)
    monkeypatch.setattr(sync, "TOKEN_FILE", tmp_path / ".token")
    monkeypatch.setenv("IG_ACCESS_TOKEN", "IGtest")
    c = db.connect()
    yield c
    c.close()


@pytest.fixture
def site(conn, tmp_path, monkeypatch):
    """Builds the pages into an empty folder and gives back what they are fed (data.js)."""
    out = tmp_path / "docs"
    monkeypatch.setattr(build_site, "OUT", out)
    monkeypatch.setattr(flags, "FLAGS_PATH", tmp_path / "flags.json")
    monkeypatch.setattr(flags, "DEAL_ADS_PATH", tmp_path / "deal_ads.json")

    def build():
        conn.commit()
        build_site.build()
        return json.loads((out / "data.js").read_text().removeprefix("window.DATA = ").rstrip(";\n"))
    build.out = out
    return build


def stamp(dt: datetime) -> str:
    """A moment the way Instagram writes it."""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+0000")


def reel(i, hours_ago=24 * 20, **kw) -> dict:
    return {"id": str(i), "caption": f"Reel {i}", "media_type": "VIDEO", "media_product_type": "REELS",
            "timestamp": stamp(datetime.now(timezone.utc) - timedelta(hours=hours_ago)),
            "permalink": f"https://www.instagram.com/reel/{i}/", "thumbnail_url": None,
            "like_count": 10, "comments_count": 1, **kw}


def counts(views, **kw) -> dict:
    return {"views": views, "reach": int(views * .8), "likes": int(views * .06), "comments": 3, "shares": 5,
            "saved": int(views * .01), "total_interactions": int(views * .08), "ig_reels_avg_watch_time": 8000.0, **kw}


class FakeInstagram:
    """Answers like InstagramClient, from lists the test fills in."""

    def __init__(self, media=(), views=None, stories=()):
        self.media, self.views, self.stories = list(media), views or {}, list(stories)
        self.insight_errors, self.asked, self.uid = [], [], "me"

    def me(self):
        return {"username": "someone", "followers_count": 1000, "follows_count": 10, "media_count": len(self.media),
                "name": "Some One", "api": "test"}

    def account_day(self, day):
        return {"views": 100, "reach": 80, "total_interactions": 9, "accounts_engaged": 7}

    def account_total(self, metric, days=30):
        return days * 100

    def demographics(self, metric="follower_demographics", timeframe="this_month"):
        return {}

    def list_media(self, limit=None):
        return self.media

    def media_insights(self, media_id, is_reel):
        self.asked.append(media_id)
        return counts(self.views.get(media_id, 1000))

    def list_stories(self):
        return self.stories

    def story_insights(self, story_id):
        return {"views": 50, "reach": 40}

    def permission_report(self):
        return ""

    def refresh_token(self):
        return "IGnew"


@pytest.fixture
def instagram(conn, monkeypatch):
    ig = FakeInstagram()
    monkeypatch.setattr(sync, "InstagramClient", lambda token, account=None: ig)
    return ig


def link(ends_in_days, name="p.jpg") -> str:
    """A picture link the way Instagram writes it: oe= says when it ends, and everything after the ? changes at every update."""
    return f"https://scontent.example/v/{name}?a={time.time_ns()}&oe={int(time.time() + ends_in_days * 86400):X}&b=2"


@pytest.fixture
def web(monkeypatch):
    """Serves one large photo for any link and notes which links were opened."""
    buf = io.BytesIO()
    exif = Image.Exif(); exif[0x010F] = "CameraMaker"
    Image.new("RGB", (1080, 1920), "#445544").save(buf, "JPEG", exif=exif)

    class Reply:
        content = buf.getvalue()
        def raise_for_status(self): pass
    opened = []
    monkeypatch.setattr(pictures.requests, "get", lambda url, timeout: opened.append(url) or Reply())
    return opened
