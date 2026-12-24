"""Opens a page the tests built in a real browser. Nothing leaves this machine: the pages are served from the test's folder."""
import json
import shutil
import subprocess

import pytest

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

needs_browser = pytest.mark.skipif(
    not shutil.which("node") or subprocess.run(["node", "-e", "require('playwright')"], capture_output=True).returncode != 0,
    reason="needs Node with Playwright")


def browse(folder, script, name="analytics.html", width=440, seen=755, full=956, touch=True):
    """Returns what `script` returns. It gets the page, and look(), which says where the pop-up is."""
    r = subprocess.run(["node", "-e", RUN, json.dumps({"folder": str(folder), "name": name, "width": width, "seen": seen, "full": full,
                                                       "touch": touch, "script": script})], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-1500:]
    got = json.loads(r.stdout)
    assert got["errors"] == []
    return got["out"]
