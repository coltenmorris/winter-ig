"""Trial reels are only shown to people who don't follow the account, so the averages leave them out."""
import json

import pytest

import flags
import sync
from conftest import reel
from ig_client import InstagramClient, InstagramError


def run(instagram, *media):
    instagram.media = list(media)
    sync.run_sync(log=lambda *_: None)


def trial(data):
    return {r["id"] for r in data["reels"] if r["trial"]}


def test_a_reel_that_is_not_in_the_feed_is_a_trial_reel(instagram, site):
    run(instagram, reel(1, is_shared_to_feed=True), reel(2, is_shared_to_feed=False))
    assert trial(site()) == {"2"}


@pytest.mark.parametrize("link", ["https://www.instagram.com/reel/2/", "https://www.instagram.com/reel/2/?igsh=abc==",
                                  "https://instagram.com/someone/reel/2", "https://www.instagram.com/p/2/"])
def test_a_trial_reel_that_was_shared_with_everyone_counts(instagram, site, link):
    run(instagram, *(reel(i, is_shared_to_feed=False) for i in (1, 2, 22)))
    flags.FLAGS_PATH.write_text(json.dumps({"on_profile": [link]}))
    assert trial(site()) == {"1", "22"}


def test_a_reel_counts_as_soon_as_instagram_says_it_is_in_the_feed(instagram, site):
    run(instagram, reel(1, is_shared_to_feed=False))
    run(instagram, reel(1, is_shared_to_feed=True))
    assert trial(site()) == set()


def test_no_answer_from_instagram_changes_nothing(instagram, site):
    run(instagram, reel(1, is_shared_to_feed=False), reel(2))
    run(instagram, reel(1), reel(2))
    assert trial(site()) == {"1"}


def test_a_reel_marked_by_hand_stays_a_trial_reel(instagram, site):
    run(instagram, reel(1, is_shared_to_feed=True))
    flags.FLAGS_PATH.write_text(json.dumps({"trial": ["1"]}))
    assert trial(site()) == {"1"}


def test_a_key_that_does_not_know_the_detail_still_lists_every_post(monkeypatch):
    asked = []

    def answer(self, path, params=None, **_):
        asked.append(params["fields"])
        if "is_shared_to_feed" in params["fields"]:
            raise InstagramError("(#100) Tried accessing nonexisting field (is_shared_to_feed)")
        return {"data": [reel(1)]}
    monkeypatch.setattr(InstagramClient, "_get", answer)
    client = InstagramClient("IGtest")
    client.host, client.uid = "https://example.com", "me"
    assert [m["id"] for m in client.list_media()] == ["1"]
    assert "is_shared_to_feed" in asked[0] and "media_product_type" in asked[-1]
