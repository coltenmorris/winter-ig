"""The small functions both pages share (site/common.js), run with Node."""
import json
import shutil
import subprocess
import time

import pytest

from conftest import ROOT

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")

DAY = 86400_000


def js(expression, **data):
    """Loads common.js with the given DATA and returns the value of a JavaScript expression."""
    data = {"reels": [], "followers": [], "profile": {}, **data}
    code = f"""
      globalThis.window = {{ DATA: {json.dumps(data)} }};
      globalThis.document = {{ querySelectorAll: () => [], querySelector: () => null, getElementById: () => null }};
      const src = require("fs").readFileSync({json.dumps(str(ROOT / "site" / "common.js"))}, "utf8");
      const out = new Function(src + "\\nreturn (" + {json.dumps(expression)} + ");")();
      console.log(JSON.stringify(out));"""
    r = subprocess.run(["node", "-e", code], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def reel(days_old, views, ad=False, kind="reel", **kw):
    return {"id": str(days_old), "kind": kind, "ad": ad, "ts": time.time() * 1000 - days_old * DAY, "tags": [],
            "total": {"views": views}, **kw}


@pytest.mark.parametrize("n, text", [
    (999_499, "999K"), (999_500, "1M"), (999_999, "1M"), (1_000_000, "1M"), (1_249_999, "1.2M"),
    (99_949, "99.9K"), (99_950, "100K"), (999, "999"), (999.6, "1K"), (1000, "1K"), (0, "0"), (None, "n/a")])
def test_short_numbers_never_read_a_thousand_thousand(n, text):
    assert js(f"fmt({json.dumps(n)})") == text


def test_the_middle_value_of_an_even_number_of_reels_is_between_the_two_in_the_middle():
    assert js("[median([4, 1, 3, 2]), median([5, 1, 9]), median([])]") == [2.5, 5, None]


@pytest.mark.parametrize("window, ages", [(30, [40, 50]), (90, [100, 170])])
def test_the_period_before_leaves_ads_out_like_the_current_one(window, ages):
    reels = [reel(ages[0], 10), reel(ages[1], 20, ad=True), reel(5, 30)]
    assert js(f'prevPool("{window}").map(r => r.total.views)', reels=reels) == [10]


def pools(reels):
    return js("""["30", "90", "all"].map(w => { const p = averagePool(w); return [p.label, p.days, p.reels.map(r => r.total.views)]; })""", reels=reels)


def test_trial_reels_and_ads_stay_out_of_every_average():
    reels = [reel(5, 1), reel(10, 2), reel(20, 3), reel(40, 4), reel(100, 5),
             reel(6, 900, trial=True), reel(50, 900, trial=True), reel(110, 900, trial=True), reel(7, 800, ad=True)]
    assert pools(reels) == [["last 30 days", 30, [1, 2, 3]], ["last 90 days", 90, [1, 2, 3, 4]], ["all time", None, [1, 2, 3, 4, 5]]]
    assert js("prevPool(90).map(r => r.total.views)", reels=reels) == [5]


def test_a_range_with_fewer_than_three_reels_uses_the_next_longer_one_and_says_so():
    assert pools([reel(5, 1), reel(10, 2), reel(40, 3), reel(200, 4)]) == [
        ["last 90 days", 90, [1, 2, 3]], ["last 90 days", 90, [1, 2, 3]], ["all time", None, [1, 2, 3, 4]]]
    assert [label for label, *_ in pools([reel(5, 1), reel(10, 2), reel(200, 4)])] == ["all time"] * 3


def test_reels_still_collecting_views_wait_three_days():
    assert pools([reel(1, 9), reel(5, 1), reel(10, 2), reel(20, 3)])[2] == ["all time", None, [1, 2, 3]]
    assert pools([reel(1, 9)])[2] == ["all time", None, [9]]  # better than nothing on a new account


def test_the_pages_say_when_trial_reels_are_left_out():
    assert "trial reels" in js("AVERAGES_NOTE", reels=[reel(5, 1), reel(6, 2, trial=True)])
    assert js("AVERAGES_NOTE", reels=[reel(5, 1), reel(6, 2)]) == ""


def test_analytics_uses_the_same_reels_as_the_media_kit():
    reels = [reel(5, 1), reel(10, 2), reel(20, 3), reel(6, 900, trial=True)]
    assert js("headlinePool().reels.map(r => r.total.views)", reels=reels) == [1, 2, 3]


def test_text_on_every_shade_of_the_time_grid_can_be_read():
    def light(c):
        v = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        v = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in v]
        return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]
    for step, (bg, ink) in enumerate(js("Array.from({ length: 101 }, (_, i) => heat(i / 100))")):
        a, b = sorted((light(bg), light(ink)), reverse=True)
        assert (a + .05) / (b + .05) >= 4.5, (step, bg, ink)


def test_a_missing_picture_says_so():
    assert "No picture" in js('picture(null, "sthumb")')
    html = js('picture("stories/1.jpg", "sthumb")')
    assert 'src="stories/1.jpg"' in html and "No picture" in html  # shown by the page only if the picture fails to load


def test_the_chart_in_the_pop_up_has_a_name_for_screen_readers():
    assert 'aria-label="Views since posting"' in js('lineChart([[0, 1], [1, 5]], { label: "Views since posting" })')
