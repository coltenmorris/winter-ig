"""What an app shows when someone pastes the media kit link: name, description and picture."""
import re

from PIL import Image

from conftest import ROOT

HTML = (ROOT / "site" / "index.html").read_text()


def meta(name):
    m = re.search(rf'<meta (?:property|name)="{re.escape(name)}" content="([^"]*)">', HTML)
    return m and m[1]


def test_the_link_shows_a_name_a_description_and_a_picture():
    assert meta("og:title") == "winter scopex | Media kit"
    assert "winter scopex" in re.search("<title>(.*?)</title>", HTML)[1]
    assert "@winterscopex" in meta("og:description") and meta("og:description") == meta("description")
    assert meta("og:url") == "https://winterscopex.com/winter-ig/"
    assert meta("twitter:card") == "summary_large_image"


def test_the_picture_has_the_size_apps_expect():
    base = "https://winterscopex.com/winter-ig/"
    assert meta("og:image").startswith(base)
    file = ROOT / "site" / meta("og:image").removeprefix(base)
    assert Image.open(file).size == (1200, 630) == (int(meta("og:image:width")), int(meta("og:image:height")))
    assert file.stat().st_size < 300_000


def test_the_picture_is_published_with_the_site(site):
    site()
    assert (site.out / "preview.jpg").exists()
