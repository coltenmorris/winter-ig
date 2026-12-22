"""Instagram's picture links stop working after about five days, so a small copy is kept with the site."""
import io
import time

import pytest
from PIL import Image

import pictures
import sync


def link(ends_in_days):
    return f"https://scontent.example/p.jpg?a=1&oe={int(time.time() + ends_in_days * 86400):X}&b=2"


def story(i, url, media_type="IMAGE"):
    key = "media_url" if media_type == "IMAGE" else "thumbnail_url"
    return {"id": str(i), "media_type": media_type, "timestamp": "2026-12-18T19:37:26+0000", "permalink": "x", key: url}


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


def test_a_small_copy_is_saved_when_a_story_is_first_seen(instagram, conn, web):
    instagram.stories = [story(1, link(5)), story(2, link(5), "VIDEO")]
    sync.sync_stories(conn, instagram, log=lambda *_: None)
    for i in "12":
        f = pictures.FOLDER / f"{i}.jpg"
        assert Image.open(f).size == (320, 569) and f.stat().st_size < 40_000
        assert b"CameraMaker" not in f.read_bytes()


def test_a_copy_is_only_fetched_once(instagram, conn, web):
    instagram.stories = [story(1, link(5))]
    for _ in range(3):
        sync.sync_stories(conn, instagram, log=lambda *_: None)
    assert len(web) == 1


def test_an_earlier_story_whose_link_still_works_gets_its_copy(instagram, conn, web):
    instagram.stories = [story(1, link(5)), story(2, link(-1))]
    real, pictures.save = pictures.save, lambda *a: False   # both were seen before copies were kept
    try:
        sync.sync_stories(conn, instagram, log=lambda *_: None)
    finally:
        pictures.save = real
    instagram.stories = []
    sync.sync_stories(conn, instagram, log=lambda *_: None)
    assert [f.name for f in pictures.FOLDER.iterdir()] == ["1.jpg"]


def test_a_picture_that_fails_never_stops_the_numbers(instagram, conn, monkeypatch):
    def broken(url, timeout): raise OSError("no connection")
    monkeypatch.setattr(pictures.requests, "get", broken)
    said = []
    instagram.stories = [story(1, link(5))]
    assert sync.sync_stories(conn, instagram, log=said.append) == 1
    assert conn.execute("SELECT views FROM story_stats").fetchone()[0] == 50
    assert "Could not save a story picture (OSError); the next run tries again." in said


def test_the_page_uses_the_copy_then_a_working_link_then_nothing(instagram, conn, site, web):
    instagram.stories = [story(1, link(5)), story(2, link(4)), story(3, link(-1))]
    sync.sync_stories(conn, instagram, log=lambda *_: None)
    (pictures.FOLDER / "2.jpg").unlink()
    thumbs = {s["id"]: s["thumb"] for s in site()["stories"]}
    assert thumbs["1"] == "stories/1.jpg"
    assert thumbs["2"].startswith("https://")
    assert thumbs["3"] is None
