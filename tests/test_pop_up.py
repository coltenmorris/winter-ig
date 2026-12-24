"""The reel pop-up, in a real browser. On a phone "100vh" is the height without the browser's own bars, so it is taller than what
you see while the address bar shows. `full` stands for that height here, `seen` for what you see."""
from datetime import datetime, timedelta, timezone
from functools import partial

import pytest

import db
from browser import browse, needs_browser
from conftest import counts, reel

SCROLLED = "await page.evaluate(() => document.querySelectorAll('dialog, dialog *').forEach(e => { e.scrollTop = 1e5; }));"

pytestmark = needs_browser


@pytest.fixture
def use(conn, site):
    """Builds the pages with one reel that has a long caption and a chart, and runs a script on one of them."""
    now = datetime.now(timezone.utc)
    db.upsert_media(conn, reel(1, 24 * 20, caption="A long caption\n" + "word " * 200))
    for days in range(20):
        db.upsert_snapshot(conn, "1", (now - timedelta(days=days)).date().isoformat(), counts(40_000 - days * 1000))
    site()

    return partial(browse, site.out)


@pytest.mark.parametrize("name", ["index.html", "analytics.html"])
@pytest.mark.parametrize("width, seen, full", [(440, 755, 956), (440, 872, 956), (375, 553, 667)])  # address bar open, folded, small phone
def test_on_a_phone_close_stays_clear_of_the_address_bar(use, name, width, seen, full):
    opened, scrolled = use("await page.evaluate(() => openReel('1')); const a = await look();" + SCROLLED + "return [a, await look()];",
                           name=name, width=width, seen=seen, full=full)
    for at in (opened, scrolled):
        assert at["close"]["top"] >= .1 * seen and at["tappable"]
        assert at["close"]["height"] >= 44  # a fingertip
        assert at["pop"]["bottom"] <= seen and 0 <= at["pop"]["left"] and at["pop"]["right"] <= width


def test_close_closes(use):
    assert use("await page.evaluate(() => openReel('1'));" + SCROLLED + "await page.tap('.close'); return (await look()).open;") is False


def test_a_tap_above_the_pop_up_closes_it_too(use):
    assert use("await page.evaluate(() => openReel('1')); await page.touchscreen.tap(200, 20); return (await look()).open;") is False


def test_the_next_reel_starts_at_its_top(use):
    assert use("await page.evaluate(() => openReel('1'));" + SCROLLED + """await page.tap('.close'); await page.evaluate(() => openReel('1'));
        return page.evaluate(() => document.querySelector('dialog').scrollTop);""") == 0


@pytest.mark.parametrize("width, seen, full, touch", [(1280, 600, 600, False), (956, 360, 440, True)])  # a small laptop, a phone on its side
def test_on_a_wide_screen_the_whole_pop_up_fits(use, width, seen, full, touch):
    opened, scrolled = use("await page.evaluate(() => openReel('1')); const a = await look();" + SCROLLED + "return [a, await look()];",
                           width=width, seen=seen, full=full, touch=touch)
    for at in (opened, scrolled):
        assert at["pop"]["top"] >= 12 and at["pop"]["bottom"] <= seen - 12 and at["tappable"]


@pytest.mark.parametrize("width", [440, 1280])
def test_close_never_covers_the_numbers(use, width):
    covered = use("""await page.evaluate(() => openReel('1'));
        return page.evaluate(() => {
          const pop = document.querySelector('dialog'), bad = new Set();
          for (let y = 0; y <= pop.scrollHeight; y += 20) {
            pop.scrollTop = y;
            const c = pop.querySelector('.close').getBoundingClientRect();
            const under = document.elementsFromPoint(c.left - 4, c.top + c.height / 2).find(e => e.matches('td'));
            const seen = document.elementFromPoint(c.left - 4, c.top + c.height / 2);
            if (under && under === seen) bad.add(under.textContent);  // a number shows right beside the button, so the button lies on its row
          }
          return [...bad];
        });""", width=width, seen=600, full=600, touch=width < 760)
    assert covered == []
