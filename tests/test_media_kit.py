"""What the media kit shows brands, in a real browser."""
import json

import pytest

import db
import flags
from browser import browse, needs_browser
from conftest import counts, reel

pytestmark = needs_browser


@pytest.fixture
def kit(conn, site):
    """Builds the media kit from posts written as (id, views, brand or None, "REELS" or "FEED") and returns the text of Brand results."""
    def show(*posts):
        for i, views, _, kind in posts:
            db.upsert_media(conn, reel(i, 24 * 9, media_product_type=kind, media_type="VIDEO" if kind == "REELS" else "CAROUSEL_ALBUM"))
            db.upsert_snapshot(conn, str(i), "2026-12-20", counts(views))
        flags.FLAGS_PATH.write_text(json.dumps({"trial": [], "ads": {str(i): {"brand": b} for i, _, b, _ in posts if b}}))
        site()
        return browse(site.out, "return page.locator('.results .reel').evaluateAll(a => a.map(x => x.innerText.replace(/\\s+/g, ' ')));", name="index.html")
    return show


def test_brand_results_shows_the_three_sponsored_reels_with_the_most_views(kit):
    shown = kit((1, 5_000, "Aurel", "REELS"), (2, 900_000, None, "REELS"), (3, 20_000, "Birch", "REELS"), (4, 70_000, "Aurel", "REELS"),
                (5, 40_000, "Cove", "REELS"), (6, 95_000, "Dune", "FEED"))
    assert [x.split()[0] for x in shown] == ["Aurel", "Cove", "Birch"]   # not the organic reel 2, and 6 is not a reel
    assert "70K views" in shown[0] and "one of 2 reels together" in shown[0] and "one of" not in shown[1]


def test_fewer_than_three_sponsored_reels_all_show_and_none_hides_the_section(kit):
    assert len(kit((1, 5_000, "Aurel", "REELS"), (2, 900_000, None, "REELS"))) == 1
    assert kit((1, 5_000, None, "REELS")) == []
