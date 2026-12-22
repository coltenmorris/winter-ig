"""Reels deleted or archived on Instagram must not count on the pages."""
import sync
from conftest import reel


def ids(data):
    return {r["id"] for r in data["reels"]}


def run(instagram, *numbers):
    instagram.media = [reel(i) for i in numbers]
    sync.run_sync(log=lambda *_: None)


def test_a_reel_no_longer_on_instagram_leaves_the_pages(instagram, site):
    run(instagram, 1, 2, 3)
    run(instagram, 1, 3)
    assert ids(site()) == {"1", "3"}


def test_its_numbers_stay_in_the_database(instagram, site, conn):
    run(instagram, 1, 2, 3)
    run(instagram, 1, 3)
    assert conn.execute("SELECT count(*) FROM media_snapshots WHERE media_id='2'").fetchone()[0] == 1


def test_a_reel_that_comes_back_shows_again(instagram, site):
    run(instagram, 1, 2, 3)
    run(instagram, 1, 3)
    run(instagram, 1, 2, 3)
    assert ids(site()) == {"1", "2", "3"}


def test_an_empty_or_badly_short_list_hides_nothing(instagram, site):
    run(instagram, 1, 2, 3, 4, 5)
    run(instagram)
    run(instagram, 1, 2)
    assert ids(site()) == {"1", "2", "3", "4", "5"}


def test_most_reels_can_go_one_sync_at_a_time(instagram, site):
    run(instagram, 1, 2, 3, 4)
    run(instagram, 1, 2)
    run(instagram, 1)
    assert ids(site()) == {"1"}


def test_the_sync_says_how_many_are_gone(instagram):
    said = []
    instagram.media = [reel(i) for i in (1, 2, 3)]
    sync.run_sync(log=said.append)
    instagram.media = [reel(i) for i in (1, 3)]
    sync.run_sync(log=said.append)
    assert "1 post is no longer on Instagram, so the pages leave it out." in said
