"""The "First 24 hours" and "First week" numbers come from counts taken around those moments."""
import math
from datetime import datetime, timedelta, timezone

import pytest

import db
import sync
from conftest import counts, reel

NOW = datetime.now(timezone.utc)


def add(conn, posted_hours_ago, readings, i="1"):
    """One reel with counts taken at the given ages (hours): [(age, views), ...]"""
    db.upsert_media(conn, reel(i, posted_hours_ago))
    posted = NOW - timedelta(hours=posted_hours_ago)
    for age, views in readings:
        at = posted + timedelta(hours=age)
        db.save_timed(conn, i, at, counts(views))
    db.upsert_snapshot(conn, i, NOW.date().isoformat(), counts(max(v for _, v in readings)))


def shown(site, mark, i="1"):
    return next(r for r in site()["reels"] if r["id"] == i)[mark]


def test_a_count_within_an_hour_of_the_mark_is_shown_as_it_is(conn, site):
    add(conn, 300, [(10, 500), (23.4, 1000), (30, 1500)])
    s = shown(site, "h24")
    assert s["views"] == 1000 and "est" not in s


def test_between_two_counts_the_value_follows_the_usual_curve(conn, site):
    add(conn, 300, [(16, 1000), (32, 2000)])
    s = shown(site, "h24")
    want = 1000 + 1000 * (math.log(24) - math.log(16)) / (math.log(32) - math.log(16))
    assert s["views"] == round(want) and s["est"] is True
    assert s["engagement"] == pytest.approx(s["interactions"] / s["views"], abs=1e-3)


@pytest.mark.parametrize("readings", [
    [(3, 100), (41, 9000)],     # the first count is far too early
    [(20, 5000), (123, 9000)],  # the next count came days later
    [(41, 9000), (60, 9500)],   # no count before the mark
    [(3, 100)],                 # nothing after it yet
])
def test_nothing_is_shown_when_no_count_is_close(conn, site, readings):
    add(conn, 300, readings)
    assert shown(site, "h24") is None


def test_a_first_count_just_after_the_mark_is_used_and_marked_approximate(conn, site):
    add(conn, 300, [(26.6, 3200), (40, 4000)])
    s = shown(site, "h24")
    assert s["views"] == 3200 and s["est"] is True


def test_the_week_is_measured_at_seven_full_days(conn, site):
    add(conn, 300, [(20, 900), (150, 4000), (186, 5000)])
    s = shown(site, "week")
    want = 4000 + 1000 * (math.log(168) - math.log(150)) / (math.log(186) - math.log(150))
    assert s["views"] == round(want) and s["est"] is True
    add(conn, 300, [(20, 900), (163, 4000), (186, 5000)], "2")
    s = shown(site, "week", "2")
    assert s["views"] == 4000 and "est" not in s


def test_only_the_counts_around_the_marks_are_kept(conn):
    add(conn, 300, [(h, 100 + h) for h in range(1, 280, 7)])
    ages = [round((datetime.fromisoformat(r[0]) - (NOW - timedelta(hours=300))).total_seconds() / 3600)
            for r in conn.execute("SELECT captured_at FROM media_timed ORDER BY captured_at")]
    assert ages == [22, 29, 162, 169]


def test_a_count_without_views_is_not_kept(conn):
    db.upsert_media(conn, reel(1, 24))
    db.save_timed(conn, "1", NOW, {"likes": 5})
    assert conn.execute("SELECT count(*) FROM media_timed").fetchone()[0] == 0


def test_every_full_sync_adds_a_count_for_young_reels_only(instagram, conn):
    instagram.media = [reel(1, 20), reel(2, 24 * 40)]
    sync.run_sync(log=lambda *_: None)
    assert [r[0] for r in conn.execute("SELECT media_id FROM media_timed")] == ["1"]


@pytest.mark.parametrize("age, asked", [
    (10, False), (23.5, True), (24.5, True), (27, True), (29, False),
    (100, False), (165, True), (170, True), (185, True), (200, False)])
def test_the_story_job_also_counts_a_reel_that_is_near_a_mark(instagram, conn, age, asked):
    db.upsert_media(conn, reel(1, age))
    sync.sync_marks(conn, instagram, log=lambda *_: None)
    assert (instagram.asked == ["1"]) is asked


def test_the_story_job_counts_once_per_mark(instagram, conn):
    """Every count is a new version of the site, so it doesn't ask again when it already has one from around the mark."""
    db.upsert_media(conn, reel(1, 23.8))
    for _ in range(2):
        sync.sync_marks(conn, instagram, log=lambda *_: None)
    assert instagram.asked == ["1"]
    db.upsert_media(conn, reel(2, 24.2))
    db.save_timed(conn, "2", NOW - timedelta(hours=0.6), counts(10))  # taken at 23.6 hours
    sync.sync_marks(conn, instagram, log=lambda *_: None)
    assert instagram.asked == ["1"]


def test_a_reel_gone_from_instagram_is_not_counted_again(instagram, conn):
    db.upsert_media(conn, reel(1, 24.2))
    conn.execute("UPDATE media SET gone_on='2026-12-01'")
    sync.sync_marks(conn, instagram, log=lambda *_: None)
    assert instagram.asked == []
