"""Small copies of story pictures, reel covers and the profile picture, kept with the site. Instagram's own picture links stop
working after about five days."""
import hashlib
import io
import re
import time
from pathlib import Path
from urllib.parse import urlparse

import requests

FOLDER = Path(__file__).with_name("docs") / "stories"
COVERS = Path(__file__).with_name("docs") / "covers"
WIDTH = 320
COVER_WIDTH = 640  # on a computer a cover fills a third of the media kit
PROFILE_WIDTH = 160


def works(url: str | None) -> bool:
    """Instagram writes into each link when it ends (oe=, in hexadecimal seconds)."""
    ends = re.search(r"[?&]oe=([0-9A-Fa-f]+)", url or "")
    return bool(url) and (not ends or int(ends[1], 16) > time.time())


def _copy(url: str, file: Path, width: int):
    from PIL import Image
    r = requests.get(url, timeout=30)
    r.raise_for_status()
    img = Image.open(io.BytesIO(r.content)).convert("RGB")
    img.thumbnail((width, width * 3))
    file.parent.mkdir(parents=True, exist_ok=True)
    img.save(file, "JPEG", quality=72, optimize=True)


def save(story_id: str, url: str | None) -> bool:
    """Keep a small copy if there is none yet and the link still works. True when one was saved."""
    file = FOLDER / f"{story_id}.jpg"
    if file.exists() or not works(url):
        return False
    _copy(url, file, WIDTH)
    return True


def link(story_id: str, url: str | None) -> str | None:
    """What the page shows: the copy, else Instagram's link while it works, else nothing."""
    return f"stories/{story_id}.jpg" if (FOLDER / f"{story_id}.jpg").exists() else url if works(url) else None


def _cover_file(item: str, url: str | None) -> Path:
    """Named after the picture as well as the reel. The picture's own name stays the same in Instagram's links while the rest
    changes at every update, so each one is fetched once, and a changed cover never shows an old copy."""
    name = urlparse(url or "").path.rsplit("/", 1)[-1]
    return COVERS / f"{item}-{hashlib.sha1(name.encode()).hexdigest()[:8]}.jpg"


def save_cover(item: str, url: str | None, width: int = COVER_WIDTH) -> bool:
    """Keep a copy of this cover, in place of the one the reel had before. True when one was saved."""
    file = _cover_file(item, url)
    if file.exists() or not works(url):
        return False
    _copy(url, file, width)
    for old in COVERS.glob(f"{item}-*.jpg"):
        if old != file:
            old.unlink()
    return True


def cover(item: str, url: str | None) -> str | None:
    """What the page shows: the copy, else Instagram's link while it works, else the cover it had before, else nothing."""
    file = _cover_file(item, url)
    if not file.exists():
        if works(url):
            return url
        file = next(iter(COVERS.glob(f"{item}-*.jpg")), None)
    return f"covers/{file.name}" if file else None


def drop_covers(keep: set[str]):
    """Remove the copies of posts that are no longer on Instagram."""
    for file in COVERS.glob("*.jpg"):
        if file.stem.rsplit("-", 1)[0] not in keep:
            file.unlink()
