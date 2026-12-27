"""Which Instagram account a key belongs to. Meta hands out several kinds, and they cannot all look it up the same way."""
import pytest

import db
import sync
from ig_client import FB_HOST, InstagramClient, InstagramError

ACCOUNT, USER = "17840000000000001", "900100200300"


def meta(monkeypatch, *answers):
    """A stand-in for Meta that only answers these paths, and notes what was asked."""
    asked, answers = [], dict(answers)

    def get(self, path, params=None, versioned=True, host=None):
        asked.append(path)
        if path in answers and all(f in answers[path] or f == "id" for f in (params or {}).get("fields", "id").split(",")):
            return answers[path]
        raise InstagramError("(#100) Tried accessing nonexisting field, or the key may not open this")
    monkeypatch.setattr(InstagramClient, "_get", get)
    return asked


def test_a_unified_login_key_finds_the_account_shared_with_it(monkeypatch):
    """For such a key "me" is a technical user without a name, Page or business portfolio to look in."""
    meta(monkeypatch, ("me", {"id": USER}), ("me/accounts", {"data": []}), ("me/assigned_instagram_accounts", {"data": [{"id": ACCOUNT}]}))
    client = InstagramClient("EAAtest")
    assert client.connect() == FB_HOST and client.uid == ACCOUNT


def test_a_key_that_cannot_look_the_account_up_opens_the_one_known_from_before(monkeypatch):
    meta(monkeypatch, ("me", {"id": USER}), (ACCOUNT, {"id": ACCOUNT, "username": "someone"}))
    client = InstagramClient("EAAtest", account=ACCOUNT)
    assert client.connect() == FB_HOST and client.uid == ACCOUNT


def test_a_known_account_that_fails_is_never_swapped_for_another(monkeypatch):
    """A key can open several accounts. If Instagram fails for a moment, the sync must stop, not save another account's numbers."""
    meta(monkeypatch, ("me", {"id": USER}), ("me/assigned_instagram_accounts", {"data": [{"id": "17840000000000002"}]}))
    client = InstagramClient("EAAtest", account=ACCOUNT)
    with pytest.raises(InstagramError, match=ACCOUNT):
        client.connect()
    assert client.uid != "17840000000000002"


def test_a_failed_sync_leaves_the_saved_account_and_numbers_alone(conn, monkeypatch):
    meta(monkeypatch, ("me", {"id": USER}), ("me/assigned_instagram_accounts", {"data": [{"id": "17840000000000002"}]}),
         ("17840000000000002", {"id": "17840000000000002", "username": "another", "followers_count": 1163, "follows_count": 1, "media_count": 1}))
    monkeypatch.setattr(sync, "get_token", lambda conn: "EAAtest")
    db.set_setting(conn, "account_id", ACCOUNT)
    before = "\n".join(conn.iterdump())
    with pytest.raises(InstagramError):
        sync.run_sync(log=lambda *_: None)
    assert sync.sync_stories(conn, log=lambda *_: None) == 0  # says so in the log and saves nothing
    assert "\n".join(conn.iterdump()) == before


def test_the_sync_remembers_the_account_for_the_next_key(conn, instagram, monkeypatch):
    given = []
    monkeypatch.setattr(sync, "InstagramClient", lambda token, account=None: given.append(account) or instagram)
    quiet = lambda *_: None  # noqa: E731
    instagram.uid = ACCOUNT
    sync.run_sync(log=quiet)
    sync.sync_stories(conn, log=quiet)
    instagram.uid = "me"  # an Instagram Login key does not say which account it is
    sync.run_sync(log=quiet)
    assert given == [None, ACCOUNT, ACCOUNT] and db.get_setting(conn, "account_id") == ACCOUNT


def test_the_live_count_reads_the_same_account_as_the_sync(conn, monkeypatch):
    """One key can open several accounts. Taking the first one listed showed another account's followers."""
    pytest.importorskip("streamlit")
    import live
    other = "17840000000000002"
    meta(monkeypatch, ("me", {"id": USER}),
         ("me/assigned_instagram_accounts", {"data": [{"id": other}, {"id": ACCOUNT}]}),
         (ACCOUNT, {"id": ACCOUNT, "username": "someone", "followers_count": 60277}),
         (other, {"id": other, "username": "another", "followers_count": 1163}))
    db.set_setting(conn, "account_id", ACCOUNT)
    live._account.clear()
    live._count.clear()
    assert live._live_count("EAAtest") == 60277


def test_the_live_count_never_falls_back_to_another_account(conn, monkeypatch):
    """When Instagram fails for a moment, the count pauses. It must not switch to the other account's number."""
    pytest.importorskip("streamlit")
    import live
    other = "17840000000000002"
    meta(monkeypatch, ("me", {"id": USER}), ("me/assigned_instagram_accounts", {"data": [{"id": other}]}),
         (other, {"id": other, "username": "another", "followers_count": 1163}))
    db.set_setting(conn, "account_id", ACCOUNT)
    live._account.clear()
    live._count.clear()
    with pytest.raises(InstagramError):
        live._live_count("EAAtest")
