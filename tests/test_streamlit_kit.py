"""The Streamlit media kit says the same as the website's, number for number, and keeps its live follower count."""
import base64
import json
import random
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import pytest

import build_site
import db
import flags
import pictures
from browser import browse, needs_browser
from conftest import ROOT, counts, reel
from kit import Kit, pct, picture, short
from test_page_code import js

NO_VIEWS = {"likes": 700, "comments": 12, "shares": 3, "saved": 4, "total_interactions": 719}  # what a key without insights gives
AUDIENCE = {"gender": {"F": 5710, "M": 330, "U": 3960},
            "age": {"18-24": 3780, "13-17": 1680, "25-34": 3350, "35-44": 730, "45-54": 330, "55-64": 65, "65+": 65},
            "country": {"US": 1360, "RU": 840, "TH": 340, "GB": 330, "ID": 310, "KR": 300}}


def post(conn, i, days_old, numbers, kind="REELS", marks=(), **about):
    """A reel (or a photo post) that grew to these numbers. marks: hours after posting at which it was also counted."""
    now, grown = datetime.now(timezone.utc), lambda part: {k: v and round(v * part) for k, v in numbers.items()}
    db.upsert_media(conn, reel(i, 24 * days_old, media_product_type=kind, media_type="VIDEO" if kind == "REELS" else "IMAGE", **about))
    for ago in range(int(days_old), -1, -5):
        db.upsert_snapshot(conn, str(i), (now.astimezone() - timedelta(days=ago)).date().isoformat(), grown(1 - ago / (days_old + 6)))
    for hours in marks:
        db.save_timed(conn, str(i), now - timedelta(days=days_old, hours=-hours), grown(hours / 400))


def busy(conn):
    """Forty reels over 200 days, with gaps in their numbers, ads, photo posts, and one reel from yesterday."""
    dice, ads = random.Random(7), {3: "Aurel", 8: "Birch & Co", 12: "Aurel", 20: "Cove", 25: "", 41: "Dune"}
    for i in range(1, 41):
        days_old = i * 3.7 if i < 17 else dice.uniform(8, 200)
        post(conn, i, days_old, counts(round(10 ** dice.uniform(2.5, 7.2)), **({"saved": None} if i % 9 == 0 else {})),
             marks=[h for h in dice.choice([(24, 168), (20, 30, 150, 190), (24,), ()]) if h < days_old * 24],
             **({"permalink": None} if i % 7 == 6 else {}))
    post(conn, 41, 12, counts(9_999_999), kind="FEED")
    post(conn, 43, 13, counts(88_000_000), kind="FEED")
    post(conn, 42, 1, counts(44_000_000), caption='Brand new, <b>still</b> counting #tag\n\n# not a heading\n\n* not a list & "quotes"')
    return {"trial": ["5"], "ads": {str(i): {"brand": brand} for i, brand in ads.items()}}


def quiet(conn):
    """Too few recent reels for the averages, nothing to compare with, and no audience."""
    for i, days_old in enumerate((1, 40, 50, 120, 121), 1):
        post(conn, i, days_old, counts(999_600 + i * 25))
    return {"trial": [], "ads": {}}


def no_views(conn):
    """A key that can't read views, so the pages go by likes."""
    for i in range(1, 9):
        post(conn, i, i * 9, {**NO_VIEWS, "likes": 700 + i * 50})
    return {"trial": [], "ads": {"2": {"brand": "Aurel"}}}


@pytest.fixture
def account(conn, site, monkeypatch):
    """Fills in an account and builds the website from it."""
    monkeypatch.setenv("CONTACT_EMAIL", "hello@example.com")
    pictures.COVERS.mkdir(parents=True)
    for i in range(1, 44):
        (pictures.COVERS / f"{i}-abc.jpg").write_bytes(b"cover %d" % i)

    def fill(posts):
        flags.FLAGS_PATH.write_text(json.dumps(posts(conn)))
        day = datetime.now().date().isoformat()
        db.upsert_account(conn, day, {"username": "someone", "followers_count": 59_936})
        db.save_profile(conn, {"username": "someone", "name": "Some One", "biography": "hi\n\nthere"})
        if posts is not quiet:
            db.replace_demographics(conn, day, AUDIENCE)
            conn.executemany("INSERT INTO demographics_monthly VALUES (?, 'viewers', ?, ?, ?)", [
                (month, k, label, n * times) for month, times in (("2026-11", 7), ("2026-12", 9)) for k, of in AUDIENCE.items() for label, n in of.items()])
            for k, v in (("views_30d", 22_073_371), ("views_90d", 67_556_887), ("views_all", 112_210_673), ("demo_refreshed_followers", "2026-12-24")):
                db.set_setting(conn, k, v)
        site()
        return site.out
    return fill


# What a part of a page says: its words, the lines of its caption, what shows on hover, where its links lead, how long its bars are,
# and its chart's line
SAYS = """const says = e => ({ words: e.textContent.replace(/\\s/g, ''),
    lines: [...e.querySelectorAll('.cap')].map(c => c.innerHTML.split(/\\n|<br>/).length), hover: [...e.querySelectorAll('[title]')].map(x => x.title),
    links: [...e.querySelectorAll('a')].map(a => a.getAttribute('href')), line: [...e.querySelectorAll('svg path')].map(p => p.getAttribute('d')).pop(),
    bars: [...e.querySelectorAll('[style]')].map(x => x.style.width).filter(w => w.endsWith('%')).map(w => parseFloat(w).toFixed(1)) }), out = {};"""
WEBSITE = "return page.evaluate(() => {" + SAYS + """
  const press = (row, find, name) => document.querySelectorAll(row + ' button').forEach(b => { b.click(); out[name + ' ' + Object.values(b.dataset)[0]] = says(document.querySelector(find)); });
  const cards = new Set(), note = () => document.querySelectorAll('.reel').forEach(c => cards.add(c.getAttribute('onclick').match(/'(.+)'/)[1]));
  press('#winseg', '#board', 'board'); press('#audseg', '#audbody', 'audience'); press('#topseg', '#topbody', 'top'); note();
  document.querySelector('#topseg button').click(); note();
  for (const h of document.querySelectorAll('h2')) if (/^(Brand|Work)/.test(h.textContent)) { const part = document.createElement('div');
    for (let e = h.nextElementSibling; e && !e.matches('h2, .foot'); e = e.nextElementSibling) part.append(e.cloneNode(true)); out[h.textContent] = says(part); }
  for (const id of cards) { openReel(id); out['reel-' + id] = says(document.querySelector('dialog')); }
  const aside = document.querySelector('#board + .note'); if (aside) out.note = says(aside);
  out.foot = says(document.querySelector('.foot')); return out; });"""
STREAMLIT = "return page.evaluate(() => {" + SAYS + """
  document.querySelectorAll('[popover]').forEach(p => { out[p.id] = says(p); p.remove(); });
  document.querySelectorAll('section').forEach(s => { out[s.id] = says(s); }); return out; });"""


@needs_browser
@pytest.mark.parametrize("posts", [busy, quiet, no_views])
def test_it_says_the_same_as_the_website(account, posts):
    folder = account(posts)
    kit = Kit(build_site.collect(), contact="hello@example.com")
    parts = {**{f"board {days or 'all'}": kit.board(days) for days in (30, 90, None)}, **{f"audience {who}": kit.audience(who) for who in kit.audiences},
             "top all": kit.top_reels(None), "top 90": kit.top_reels(90), "Brand results": kit.brand_results(),
             "Brand partnerships": kit.brand_partnerships(), "Work with me": kit.work_with_me(), "note": kit.averages_note, "foot": kit.foot()}
    assert not any("\n" in part for part in parts.values())  # Streamlit would read what follows an empty line as headings and lists
    (folder / "kit.html").write_text('<!doctype html><meta charset="utf-8">' + "".join(f'<section id="{name}">{part}</section>' for name, part in parts.items() if part))
    website, streamlit = browse(folder, WEBSITE, name="index.html"), browse(folder, STREAMLIT, name="kit.html")
    assert sorted(streamlit) == sorted(website)
    for part in website:
        assert streamlit[part] == website[part], part


def test_numbers_are_shortened_like_on_the_website():
    whole = [None, 0, 7, 999, 1000, 1050, 1250, 2350, 99_949, 99_950, 100_500, 999_499, 999_500, 1_050_000, 1_250_000, 12_345_678]
    shares = [None, 0, .00049, .0005, .0785, .07849, .1235, .125, 1]
    assert [short(n) for n in [*whole, 999.4, 999.5, 262_349.5]] == js(f"{json.dumps([*whole, 999.4, 999.5, 262_349.5])}.map(n => fmt(n))")
    assert [pct(n) for n in shares] == js(f"{json.dumps(shares)}.map(n => pct(n))")


def test_a_reel_shows_its_saved_cover(account):
    account(busy)
    kit = Kit(build_site.collect())
    top = max(kit.reels, key=lambda r: r["total"]["views"])
    assert f"base64,{base64.b64encode(b'cover ' + top['id'].encode()).decode()}'" in kit.top_reels(None).split("</div>")[0]
    assert picture("https://scontent.example/p.jpg") == "https://scontent.example/p.jpg"  # no copy yet
    assert picture("covers/replaced-a-moment-ago.jpg") is None and picture(None) is None


# ---------------- the page (media_kit.py) ----------------
@pytest.fixture
def page(account, monkeypatch):
    """Runs the Streamlit page without a browser. `followers` is what Instagram answers when the live count asks."""
    testing = pytest.importorskip("streamlit.testing.v1")
    import streamlit as st
    from ig_client import InstagramClient
    monkeypatch.setenv("IG_ACCESS_TOKEN", "EAAtest")
    monkeypatch.setattr(InstagramClient, "connect", lambda self: None)
    monkeypatch.setattr(InstagramClient, "_get", lambda self, path, params=None, **kw: {"followers_count": open.followers})

    def open(posts=None):
        if posts:
            account(posts)
        st.cache_data.clear()
        app = testing.AppTest.from_file(str(ROOT / "media_kit.py"), default_timeout=30).run()
        assert not app.exception
        return app
    open.followers = 59_998
    return open


def shown(app) -> list[str]:
    return [m.value for m in app.markdown]


@needs_browser
@pytest.mark.parametrize("posts", [busy, quiet])
def test_the_page_has_the_sections_of_the_website_in_its_order(page, account, site, posts):
    app = page(posts)
    assert not [m for m in shown(app) for line in m.splitlines() if not line.strip()]  # an empty line would end the HTML for Streamlit
    website = browse(site.out, "return page.evaluate(() => [...document.querySelectorAll('h2')].map(h => h.textContent));", name="index.html")
    assert [m.removeprefix("## ") for m in shown(app) if m.startswith("## ")] == website
    kit = Kit(build_site.collect(), contact="hello@example.com")
    for part in (kit.board(90) + kit.averages_note, *map(kit.audience, kit.audiences[:1]), kit.top_reels(None), kit.brand_results(), kit.brand_partnerships(),
                 kit.work_with_me(), kit.foot()):
        assert part in shown(app) or not part


def test_the_switches_change_the_numbers(page):
    app = page(busy)
    kit = Kit(build_site.collect(), contact="hello@example.com")
    for key, choice, part in (("win", "Last 30 days", kit.board(30) + kit.averages_note), ("win", "All time", kit.board(None) + kit.averages_note),
                              ("aud", "Viewers, all time", kit.audience("viewers")), ("top_range", "Last 90 days", kit.top_reels(90))):
        assert part not in shown(app)
        app.segmented_control(key=key).set_value(choice).run()
        assert part in shown(app)


@pytest.mark.parametrize("posts", [busy, quiet])
def test_the_live_count_takes_the_place_of_the_follower_number_and_the_rest_stays(page, posts):
    app = page(posts)
    hero, *rest = shown(app)
    assert '<div class="n">59.9K</div>' in hero and "live-hero" not in hero
    app.toggle(key="live_kit").set_value(True).run()
    beside, live, *others = shown(app)
    assert 'aria-label="59,998 followers"' in live and "Updates every 5 seconds" in live
    assert "59.9K" not in beside and "Some One" in beside
    assert others == rest


def test_before_the_first_sync_the_page_says_so(page, conn):
    assert any("after the first sync" in m for m in shown(page()))


UPDATE = """
import os
from streamlit.testing.v1 import AppTest
styles = lambda: AppTest.from_file(os.path.abspath("app.py"), default_timeout=30).run().markdown[0].value
assert "/* newer */" not in styles()
text = open("shared.py").read().replace("/* Reel cards", "/* newer */ /* Reel cards")
open("shared.py", "w").write(text)
os.utime("shared.py", (2e9, 2e9))
print("newer" if "/* newer */" in styles() else "still the old styles")
"""


def test_after_an_update_the_app_uses_only_the_new_files(tmp_path):
    """Online, an update replaces the files of the running app. Streamlit reads the pages again, but keeps the other files in memory."""
    pytest.importorskip("streamlit")
    for file in [*ROOT.glob("*.py"), ROOT / "thermal.css"]:
        shutil.copy(file, tmp_path)
    ran = subprocess.run([sys.executable, "-c", UPDATE], cwd=tmp_path, capture_output=True, text=True)
    assert ran.stdout.strip() == "newer", ran.stdout + ran.stderr[-600:]


@pytest.fixture
def styled(account, monkeypatch):
    """Writes a part of the kit into a plain page with the styles of the Streamlit app, for looks at any screen size."""
    shared = pytest.importorskip("streamlit") and __import__("shared")
    css = []
    monkeypatch.setattr(shared.st, "markdown", lambda html, **kw: css.append(html))
    shared.inject_css()

    def write(part):
        folder = account(busy)
        (folder / "kit.html").write_text('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
                                         + css[0] + part(Kit(build_site.collect())))
        return folder
    return write


@needs_browser
def test_country_names_fit_on_a_phone(styled):
    folder = styled(lambda kit: kit.audience("followers"))
    cut = "return page.evaluate(() => [...document.querySelectorAll('.lbl')].filter(l => l.scrollWidth > l.clientWidth).map(l => l.textContent));"
    assert browse(folder, cut, name="kit.html", width=375) == []


@needs_browser
@pytest.mark.parametrize("width, seen, full", [(440, 755, 956), (375, 553, 667), (1280, 600, 600)])  # a phone with its address bar open, a small one, a laptop
def test_a_tap_on_a_reel_opens_its_numbers_and_close_closes_them(styled, width, seen, full):
    at = browse(styled(lambda kit: kit.top_reels(None)), """
      const card = page.locator('.reel').nth(1), id = await card.getAttribute('popovertarget'), pop = page.locator('#' + id), out = { before: await pop.isVisible() };
      const look = () => pop.evaluate(e => { const box = x => { const { left, right, top, bottom, height } = x.getBoundingClientRect(); return { left, right, top, bottom, height }; };
        const x = e.querySelector('.close'), at = box(x), hit = document.elementFromPoint((at.left + at.right) / 2, (at.top + at.bottom) / 2);
        return { pop: box(e), close: at, tappable: x.contains(hit) }; });
      out.pictures = await card.evaluate(c => [c.querySelector('.thumb'), c.parentElement.querySelector('.mhead .thumb')].map(t => getComputedStyle(t).backgroundImage.slice(0, 27)));
      await card.click(); out.opened = await look();
      await pop.evaluate(e => [e, ...e.querySelectorAll('*')].forEach(x => { x.scrollTop = 1e5; })); out.scrolled = await look();
      await pop.locator('.close').click(); out.after = await pop.isVisible(); return out;""", name="kit.html", width=width, seen=seen, full=full, touch=width < 760)
    assert at["before"] is False and at["after"] is False
    assert at["pictures"] == ['url("data:image/jpeg;base64'] * 2  # one copy serves the card and its pop-up
    for look in (at["opened"], at["scrolled"]):
        assert look["tappable"] and 0 <= look["pop"]["left"] and look["pop"]["right"] <= width and look["pop"]["bottom"] <= seen
        assert look["pop"]["top"] >= (.1 * seen if width < 760 else 12) and look["close"]["height"] >= (44 if width < 760 else 28)  # a fingertip, a mouse
