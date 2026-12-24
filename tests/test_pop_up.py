"""The reel pop-up in a real browser. Skipped where Node with Playwright is not installed. Nothing leaves this machine: the pages
are served from the test's folder.

On a phone "100vh" is the height without the browser's own bars, so it is taller than what you see while the address bar shows.
`full` stands for that height here, `seen` for what you see."""
import json
import shutil
import subprocess
from datetime import datetime, timedelta, timezone

import pytest

import db
from conftest import counts, reel

RUN = """
const { chromium } = require('playwright'), fs = require('fs'), path = require('path');
const { folder, name, width, seen, full, touch, script } = JSON.parse(process.argv[1]);
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css' };
(async () => {
  const browser = await chromium.launch();
  const context = await browser.newContext({ viewport: { width, height: seen }, hasTouch: touch, isMobile: touch, reducedMotion: 'reduce' });
  context.setDefaultTimeout(4000);
  const page = await context.newPage(), errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.route(/./, route => {
    const url = new URL(route.request().url()), file = path.join(folder, url.pathname);
    if (url.host !== 'site.test' || !fs.existsSync(file)) return route.fulfill({ status: 404, body: '' });
    let body = fs.readFileSync(file);
    if (file.endsWith('.css')) body = String(body).replace(/([0-9.]+)vh\\b/g, (_, n) => n * full / 100 + 'px');
    return route.fulfill({ body, contentType: TYPES[path.extname(file)] || 'application/octet-stream' });
  });
  await page.goto('https://site.test/' + name, { waitUntil: 'load' });
  const look = () => page.evaluate(() => {
    const box = e => { const { left, right, top, bottom, width, height } = e.getBoundingClientRect(); return { left, right, top, bottom, width, height }; };
    const pop = document.querySelector('dialog'), x = pop.querySelector('.close'), at = box(x);
    const hit = document.elementFromPoint((at.left + at.right) / 2, (at.top + at.bottom) / 2);
    return { open: pop.open, pop: box(pop), close: at, tappable: x.contains(hit) };
  });
  const out = await new Function('page', 'look', 'return (async () => {' + script + '})()')(page, look);
  console.log(JSON.stringify({ out, errors }));
  await browser.close();
})().catch(e => { console.error(e.stack); process.exit(1); });
"""
SCROLLED = "await page.evaluate(() => document.querySelectorAll('dialog, dialog *').forEach(e => { e.scrollTop = 1e5; }));"

pytestmark = pytest.mark.skipif(
    not shutil.which("node") or subprocess.run(["node", "-e", "require('playwright')"], capture_output=True).returncode != 0,
    reason="needs Node with Playwright")


@pytest.fixture
def use(conn, site):
    """Builds the pages with one reel that has a long caption and a chart, and runs a script on one of them."""
    now = datetime.now(timezone.utc)
    db.upsert_media(conn, reel(1, 24 * 20, caption="A long caption\n" + "word " * 200))
    for days in range(20):
        db.upsert_snapshot(conn, "1", (now - timedelta(days=days)).date().isoformat(), counts(40_000 - days * 1000))
    site()

    def run(script, name="analytics.html", width=440, seen=755, full=956, touch=True):
        r = subprocess.run(["node", "-e", RUN, json.dumps({"folder": str(site.out), "name": name, "width": width, "seen": seen,
                                                           "full": full, "touch": touch, "script": script})],
                           capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stderr[-1500:]
        got = json.loads(r.stdout)
        assert got["errors"] == []
        return got["out"]
    return run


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
