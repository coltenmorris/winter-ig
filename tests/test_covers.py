"""Reel covers and the profile picture are kept with the site too, so they stay up when an update is late."""
import re

import pytest
from PIL import Image

import pictures
import sync
from conftest import link, reel


def run(instagram, log=lambda *_: None, avatar=None, **covers):
    """A full sync. covers: r1="a.jpg" is reel 1 with the picture a.jpg as its cover."""
    instagram.media = [reel(k[1:], thumbnail_url=v if "://" in v else link(5, v)) for k, v in covers.items()]
    me = type(instagram).me(instagram)
    instagram.me = lambda: {**me, "profile_picture_url": link(5, avatar)} if avatar else me
    sync.run_sync(log=log)


def files():
    return sorted(f.name for f in pictures.COVERS.glob("*"))


def test_the_pages_use_copies_and_no_instagram_picture_links(instagram, site, web):
    run(instagram, avatar="me.jpg", r1="a.jpg", r2="b.jpg")
    data = site()
    shown = [data["profile"]["pic"], *(r["thumb"] for r in data["reels"])]
    assert len(shown) == 3 and all(re.fullmatch(r"covers/(profile|1|2)-\w+\.jpg", s) and (site.out / s).exists() for s in shown)


def test_a_copy_is_sharp_enough_and_small(instagram, conn, web):
    run(instagram, avatar="me.jpg", r1="a.jpg")
    cover, me = pictures.COVERS / files()[0], pictures.COVERS / files()[1]
    assert Image.open(cover).size[0] == 640 and Image.open(me).size[0] == 160
    assert b"CameraMaker" not in cover.read_bytes()


def test_the_same_picture_is_fetched_once_although_its_link_changes(instagram, conn, web):
    for _ in range(3):
        run(instagram, avatar="me.jpg", r1="a.jpg")
    assert len(web) == 2


def test_a_changed_cover_takes_the_place_of_the_old_one(instagram, site, web):
    run(instagram, r1="a.jpg")
    before = files()
    run(instagram, r1="b.jpg")
    assert len(files()) == 1 and files() != before
    assert site()["reels"][0]["thumb"] == f"covers/{files()[0]}"


def test_the_copy_leaves_with_its_reel_and_comes_back_with_it(instagram, conn, web):
    run(instagram, avatar="me.jpg", r1="a.jpg", r2="b.jpg", r3="c.jpg")
    three = files()
    run(instagram, avatar="me.jpg", r1="a.jpg", r2="b.jpg")
    assert len(files()) == 3 and not any(f.startswith("3-") for f in files())
    run(instagram, avatar="me.jpg", r1="a.jpg", r2="b.jpg", r3="c.jpg")
    assert files() == three


def test_when_a_new_cover_cannot_be_saved_the_page_falls_back(instagram, site, web, monkeypatch):
    run(instagram, r1="a.jpg")
    old = files()

    def broken(url, timeout): raise OSError("no connection")
    monkeypatch.setattr(pictures.requests, "get", broken)
    run(instagram, r1="b.jpg")
    assert site()["reels"][0]["thumb"].startswith("https://")   # Instagram's own link, while it works
    run(instagram, r1=link(-1, "b.jpg"))
    assert files() == old and site()["reels"][0]["thumb"] == f"covers/{old[0]}"   # then the cover it had before
    run(instagram, r2=link(-1, "c.jpg"))
    assert site()["reels"][0]["thumb"] is None


def test_pictures_that_fail_never_stop_the_numbers_and_are_not_tried_forever(instagram, conn, monkeypatch):
    tried, said = [], []

    def broken(url, timeout): tried.append(url); raise OSError("no connection")
    monkeypatch.setattr(pictures.requests, "get", broken)
    run(instagram, log=said.append, **{f"r{i}": f"{i}.jpg" for i in range(1, 30)})
    assert conn.execute("SELECT count(*) FROM media_snapshots").fetchone()[0] == 29
    assert len(tried) == 3 and said[-1] == "Sync complete."
    assert [s for s in said if "cover" in s] == ["Could not save a reel cover (OSError); the next run tries again."]
