"""Small copies of story pictures, kept with the site. Instagram's own picture links stop working after about five days."""
import io
import re
import time
from pathlib import Path

import requests

FOLDER = Path(__file__).with_name("docs") / "stories"
WIDTH = 320


def works(url: str | None) -> bool:
    """Instagram writes into each link when it ends (oe=, in hexadecimal seconds)."""
    ends = re.search(r"[?&]oe=([0-9A-Fa-f]+)", url or "")
    return bool(url) and (not ends or int(ends[1], 16) > time.time())


def save(story_id: str, url: str | None) -> bool:
    """Keep a small copy if there is none yet and the link still works. True when one was saved."""
    file = FOLDER / f"{story_id}.jpg"
    if file.exists() or not works(url):
        return False
    from PIL import Image
    r = requests.get(url, timeout=30)
    r.raise_for_status()
    img = Image.open(io.BytesIO(r.content)).convert("RGB")
    img.thumbnail((WIDTH, WIDTH * 3))
    FOLDER.mkdir(parents=True, exist_ok=True)
    img.save(file, "JPEG", quality=72, optimize=True)
    return True


def link(story_id: str, url: str | None) -> str | None:
    """What the page shows: the copy, else Instagram's link while it works, else nothing."""
    return f"stories/{story_id}.jpg" if (FOLDER / f"{story_id}.jpg").exists() else url if works(url) else None
