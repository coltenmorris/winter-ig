"""Entry point.  Run with:  streamlit run app.py"""
import sys
from pathlib import Path

import streamlit as st


@st.cache_resource(show_spinner=False, max_entries=1)
def forget_old_files(written: dict):
    """An update online replaces the files of the running app. If nobody has it open at that moment, Streamlit reads the pages
    again but keeps the other files (shared.py, kit.py...) in memory, which would mix old and new. This runs once per update."""
    for name in written:
        sys.modules.pop(name, None)


forget_old_files({f.stem: f.stat().st_mtime_ns for f in sorted(Path(__file__).parent.glob("*.py"))})

from shared import chart_theme, inject_css  # noqa: E402  (only after the line above)

st.set_page_config(page_title="Media Kit", page_icon="🌿", layout="wide")
inject_css()
chart_theme()

nav = st.navigation([
    st.Page("media_kit.py", title="Media kit", default=True),
    st.Page("creator.py", title="Creator analytics"),
    st.Page("calendar_page.py", title="Posting calendar", url_path="calendar"),
], position="hidden")
nav.run()
if nav.title == "Media kit":
    # Replay the latest follower milestone, at the bottom of the page
    import db
    from live import replay_milestone_button
    _c = db.connect()
    _f = _c.execute("SELECT followers FROM account_snapshots ORDER BY captured_date DESC LIMIT 1").fetchone()
    _c.close()
    replay_milestone_button(int(_f[0]) if _f and _f[0] is not None else None)
