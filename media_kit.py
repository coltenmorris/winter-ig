"""Partner-facing media kit: the same sections as on the website (kit.py), plus a live follower count."""
import html

import streamlit as st

import build_site
import db
import flags as flags_mod
from kit import Kit, picture
from shared import cfg, fmt_num


@st.cache_data(ttl=300, show_spinner=False)
def site_data(saved: list) -> dict:
    """What the website is built from. `saved` is when the files behind it last changed, so a sync shows up right away."""
    return build_site.collect()


data = site_data([f.stat().st_mtime if f.exists() else 0 for f in (db.DB_PATH, flags_mod.FLAGS_PATH, flags_mod.DEAL_ADS_PATH,
                                                                   build_site.ROOT / "partners.json")])
if not data["reels"] or not data["followers"]:
    st.header("Media kit")
    st.write("Stats will appear here after the first sync.")
    st.stop()

esc = html.escape
kit, profile = Kit(data, contact=cfg("CONTACT_EMAIL")), data["profile"]


def show(part: str):
    st.markdown(part, unsafe_allow_html=True)


# ---------------- hero ----------------
followers = data["followers"][-1]["n"]
handle = profile["username"] or ""
name = cfg("CREATOR_NAME") or profile["name"] or handle
bio = cfg("CREATOR_TAGLINE") or profile["bio"] or ""
created = cfg("ACCOUNT_CREATED", "June 15th, 2026")
pic = picture(profile["pic"])
avatar = (f'<img class="avatar" src="{esc(pic)}" alt="" referrerpolicy="no-referrer">' if pic
          else f'<div class="avatar">{esc(name[:1].upper())}</div>')
# An empty line would end the HTML for Streamlit, so one in the bio gets a space
bio = "\n".join(line.strip() and esc(line) or "&nbsp;" for line in bio.splitlines())
count_html = f"""  <div class="count glass">
    <span class="px"></span>
    <div class="n">{fmt_num(followers)}</div>
    <div class="l">followers on Instagram</div>
    <div class="stripes short" style="margin-top:22px"></div>
  </div>
"""
id_html = (f'<div class="id glass"><h1>{esc(name)}</h1><div class="stripes" style="margin-top:14px"></div>'
           f'<div class="row"><span class="handle">@{esc(handle)}</span>{avatar}</div>'
           + (f'<div class="bio">{bio}</div>' if bio else "")
           + (f'<div class="created">Account created {esc(created)}</div>' if created else "")
           + kit.contact + "</div>")

WINDOWS = {"Last 30 days": 30, "Last 90 days": 90, "All time": None}


def board_block():
    """The time-range switch sitting right above the numbers it controls."""
    with st.container(key="winbox"):
        win = st.segmented_control("Time range", list(WINDOWS), default="Last 90 days", key="win", label_visibility="collapsed")
        show(kit.board(WINDOWS[win or "Last 90 days"]) + kit.averages_note)


live_on = st.session_state.get("live_kit", False)
if live_on:
    # Live count takes the place of the big follower number (switch is at the bottom of the page)
    from live import live_followers
    left, right = st.columns([7, 5], vertical_alignment="bottom")
    with left:
        st.markdown(f'<div class="hero solo">{id_html}</div>', unsafe_allow_html=True)
    with right:
        live_followers(int(followers), hero=True)
    board_block()
else:
    st.markdown(f'<div class="hero">{count_html}{id_html}</div>', unsafe_allow_html=True)
    board_block()

# ---------------- audience ----------------
AUDIENCES = {"Followers": "followers", "Viewers, all time": "viewers"}
options = [name for name, who in AUDIENCES.items() if who in kit.audiences]
if options:
    st.markdown("## Who's watching")
    pick = options[0]
    if len(options) > 1:
        pick = st.segmented_control("Audience", options, default=pick, key="aud", label_visibility="collapsed") or pick
    show(kit.audience(AUDIENCES[pick]))

# ---------------- reels ----------------
st.markdown("## Top reels")
top_range = st.segmented_control("Top reels range", ["All time", "Last 90 days"], default="All time",
                                 key="top_range", label_visibility="collapsed")
show(kit.top_reels(90 if top_range == "Last 90 days" else None))

# ---------------- brands ----------------
for title, part in (("Brand results", kit.brand_results()), ("Brand partnerships", kit.brand_partnerships()),
                    ("Work with me", kit.work_with_me())):
    if part:
        st.markdown(f"## {title}")
        show(part)

show(kit.foot())

# ---------------- live follower count (off by default, switch at the very bottom) ----------------
st.toggle("Show live follower count", value=False, key="live_kit",
          help="Replaces the follower number at the top with a live count that updates every 5 seconds.")
