"""The clock (clock.yml): GitHub's schedule skips most runs, so each round starts what is due and then the next round."""
from datetime import datetime, timedelta, timezone

import pytest

import clock

NOW = datetime(2026, 12, 22, 18, 0, tzinfo=timezone.utc)


def ago(minutes):
    return (NOW - timedelta(minutes=minutes)).isoformat().replace("+00:00", "Z")


class GitHub:
    """Stands in for GitHub: answers what the clock asks and remembers what it starts."""

    def __init__(self, wait=15, private=False, runs=(), stats=60, stories=50, broken=0):
        self.wait, self.private, self.runs, self.stats, self.stories, self.broken = wait, private, list(runs), stats, stories, broken
        self.started = []

    def __call__(self, path, **fields):
        if path.endswith("/dispatches"):
            if self.broken:
                self.broken -= 1
                raise RuntimeError("GitHub is having a moment")
            self.started.append((path.split("/")[-2], fields))
            return {}
        if "/environments/" in path:
            if self.wait is None:
                raise RuntimeError("HTTP 404")
            return {"name": "timer", "protection_rules": [{"type": "wait_timer", "wait_timer": self.wait}] if self.wait else []}
        if "/commits" in path:
            commits = [("Story and new-reel counts Dec 22, 9 AM PT", 30)] + ([("Instagram stats Dec 22, 3 AM PT", self.stats)] if self.stats else [])
            return [{"commit": {"message": text, "committer": {"date": ago(m)}}} for text, m in commits]
        if "stories.yml/runs" in path:
            return {"workflow_runs": [{"run_started_at": ago(self.stories)}] if self.stories else []}
        if "/actions/runs" in path:
            return {"workflow_runs": self.runs}
        return {"private": self.private}


def run(id, name="clock.yml", status="waiting"):
    return {"id": id, "path": f".github/workflows/{name}", "status": status}


def ready(github, me=50, previous=None):
    return clock.ready(github, "me/ig", me, previous)[0]


def test_a_round_starts_when_the_timer_is_set_up():
    assert ready(GitHub(runs=[run(50, status="in_progress")]))


@pytest.mark.parametrize("github", [GitHub(wait=None), GitHub(wait=0), GitHub(wait=1)])
def test_without_a_real_wait_it_never_starts(github):
    """Otherwise each round would start the next one at once, all day."""
    assert not ready(github)


def test_it_never_runs_in_a_private_repository():
    assert not ready(GitHub(private=True))  # there every run uses up paid minutes


def test_there_is_only_one_clock():
    assert not ready(GitHub(runs=[run(50, status="in_progress"), run(49)]))  # one is already waiting
    assert ready(GitHub(runs=[run(50, status="in_progress"), run(49, status="in_progress")]), previous=49)  # the round that started this one
    assert ready(GitHub(runs=[run(50, status="in_progress"), run(51)]))  # of two that start together, the older one goes on


def do_round(github, waited=16):
    clock.do_round(github, "me/ig", "main", 50, NOW - timedelta(minutes=waited), NOW, pause=0)
    return github.started


NEXT = ("clock.yml", {"ref": "main", "previous": "50"})
STORIES = ("stories.yml", {"ref": "main"})
SYNC = ("sync.yml", {"ref": "main", "only_if_due": "true"})


def test_stories_are_saved_every_forty_minutes():
    assert do_round(GitHub(stories=50)) == [STORIES, NEXT]
    assert do_round(GitHub(stories=20)) == [NEXT]
    assert do_round(GitHub(stories=None)) == [STORIES, NEXT]


def test_everything_is_synced_every_seven_hours():
    assert do_round(GitHub(stats=60 * 7 + 1)) == [SYNC, NEXT]
    assert do_round(GitHub(stats=None)) == [SYNC, NEXT]


@pytest.mark.parametrize("busy", ["sync.yml", "stories.yml"])
def test_nothing_is_started_twice(busy):
    assert do_round(GitHub(stats=900, runs=[run(48, name=busy, status="in_progress")])) == [NEXT]


def test_a_round_that_did_not_wait_starts_nothing():
    assert do_round(GitHub(stats=900), waited=1) == []


def test_a_hiccup_does_not_stop_the_clock():
    assert do_round(GitHub(broken=1)) == [NEXT]  # the stories failed to start, the next round still does
    assert do_round(GitHub(broken=3)) == [NEXT]  # tried again
    with pytest.raises(RuntimeError):
        do_round(GitHub(broken=9))
