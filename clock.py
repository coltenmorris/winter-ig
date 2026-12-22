"""Keeps the Instagram numbers on time (.github/workflows/clock.yml).

GitHub's own schedule skips most runs. The clock restarts itself instead: each round waits in the "timer" environment (waiting
there uses no computer time), starts whatever is due, then starts the next round. `ready` runs before the wait and `do_round`
after it. Without a real wait a round would start the next one at once, over and over, so then it stops.
"""
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from urllib.request import Request, urlopen

LEAST_WAIT = 5  # minutes
STORIES_EVERY = timedelta(minutes=40)
FULL_SYNC_EVERY = timedelta(hours=7)


def github(path, **fields):
    """Ask GitHub's API; with fields, start a workflow (`ref` and its inputs)."""
    ref = fields.pop("ref", None)
    req = Request(f"https://api.github.com/{path}", method="POST" if ref else "GET", data=json.dumps({"ref": ref, "inputs": fields}).encode() if ref else None,
                  headers={"Authorization": f"Bearer {os.environ['GH_TOKEN']}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
    with urlopen(req, timeout=30) as answer:
        return json.loads(answer.read() or b"{}")


def when(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def _unfinished(api, repo):
    return [r for r in api(f"repos/{repo}/actions/runs?per_page=50").get("workflow_runs") or [] if r.get("status") != "completed"]


def _is(run, workflow):
    return str(run.get("path") or "").split("@")[0].endswith("/" + workflow)


def ready(api, repo, me, previous=None):
    """Whether this round may wait and go on, and why. `previous`: the round that started this one (it is just finishing)."""
    if api(f"repos/{repo}").get("private") is not False:
        return False, "This repository is private, where every run uses up paid minutes. The clock stays off."
    try:
        rules = api(f"repos/{repo}/environments/timer").get("protection_rules") or []
    except Exception:  # not created yet
        rules = []
    wait = max([int(r.get("wait_timer") or 0) for r in rules if r.get("type") == "wait_timer"], default=0)
    if wait < LEAST_WAIT:
        return False, ("The clock is not set up yet: Settings > Environments > New environment, name it timer, tick Wait timer, "
                       "enter 15, Save protection rules. Then run this again.")
    if any(_is(r, "clock.yml") and r["id"] < me and r["id"] != previous for r in _unfinished(api, repo)):
        return False, "The clock is already running."
    return True, f"Next round in {wait} minutes."


def _start(api, repo, workflow, tries=1, pause=20, **fields):
    for left in range(tries - 1, -1, -1):
        try:
            api(f"repos/{repo}/actions/workflows/{workflow}/dispatches", **fields)
            print(f"Started {workflow}.")
            return
        except Exception as e:
            print(f"Could not start {workflow}: {e}", file=sys.stderr)
            if not left:
                raise
            time.sleep(pause)


def _due(api, repo, now):
    """The workflow to start now, if any."""
    if any(_is(r, "sync.yml") or _is(r, "stories.yml") for r in _unfinished(api, repo)):
        return None
    commits = api(f"repos/{repo}/commits?per_page=100")
    full = next((c["commit"]["committer"]["date"] for c in commits if c["commit"]["message"].startswith("Instagram stats")), None)
    if not full or now - when(full) >= FULL_SYNC_EVERY:
        return "sync.yml"  # saves the stories too
    saved = api(f"repos/{repo}/actions/workflows/stories.yml/runs?status=success&per_page=1").get("workflow_runs") or []
    return "stories.yml" if not saved or now - when(saved[0]["run_started_at"]) >= STORIES_EVERY else None


def do_round(api, repo, branch, me, started, now, pause=20):
    if now - started < timedelta(minutes=LEAST_WAIT):
        print("::warning::The timer did not wait, so the clock stops here. Check the timer environment's wait time.")
        return
    try:
        due = _due(api, repo, now)
        if due:
            _start(api, repo, due, ref=branch, **({"only_if_due": "true"} if due == "sync.yml" else {}))
        else:
            print("Nothing is due.")
    except Exception as e:  # the next round tries again
        print(f"Skipped this time: {e}", file=sys.stderr)
    _start(api, repo, "clock.yml", tries=4, pause=pause, ref=branch, previous=str(me))


def main(what):
    repo, me = os.environ["GITHUB_REPOSITORY"], int(os.environ["GITHUB_RUN_ID"])
    if what == "ready":
        go, why = ready(github, repo, me, int(os.environ.get("PREVIOUS") or 0) or None)
        print(f"go={'yes' if go else 'no'}")
        print(("" if go or "already" in why else "::notice::") + why, file=sys.stderr)
        return
    started = when(github(f"repos/{repo}/actions/runs/{me}")["run_started_at"])
    do_round(github, repo, os.environ["GITHUB_REF_NAME"], me, started, datetime.now(timezone.utc))


if __name__ == "__main__":
    main(sys.argv[1])
