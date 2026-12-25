"""The media kit's sections as HTML for the Streamlit page (media_kit.py): the same numbers and words as on the website, worked
out the same way (site/index.html and site/common.js). When one of them changes, tests/test_streamlit_kit.py fails until the
other says the same."""
import base64
import html
import math
import time
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from statistics import mean, median

import pictures

esc = html.escape
MOSS, FERN = "#4E6A47", "#8FAF78"
DAY = 86400
FEW = 3  # with fewer reels than this there is no average or comparison worth showing
MEASURES = [("views", "Views"), ("reach", "Accounts reached"), ("likes", "Likes"), ("comments", "Comments"), ("shares", "Shares"),
            ("saved", "Saves"), ("engagement", "Engagement rate"), ("watch_s", "Avg watch time")]


# ---------------- numbers ----------------
def fixed(n, places=1) -> str:
    """With this many decimals, a 5 rounded up like in the browser (Python rounds 1.25 down to 1.2)."""
    return str(Decimal(n).quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP))


def whole(n) -> int:
    return math.floor(n + .5)


def short(n) -> str:
    if n is None:
        return "n/a"
    if n >= 999_500:  # each limit is where the shorter form would round up to the next one
        return fixed(n / 1e6).removesuffix(".0") + "M"
    if n >= 99_950:
        return f"{whole(n / 1e3)}K"
    if n >= 999.5:
        return fixed(n / 1e3).removesuffix(".0") + "K"
    return str(whole(n))


def pct(share) -> str:
    return "n/a" if share is None else fixed(share * 100) + "%"


def change(now, before, what: str, points=False) -> str:
    """"▲ 12%" against the period before, or nothing when there is nothing to compare with. points: for shares, in percentage points."""
    if now is None or before is None or (before == 0 and not points):
        return ""
    by = (now - before) * 100 if points else (now - before) / before * 100
    size, hover = abs(by), esc(what)
    if size < .05:
        return f'<span class="chg flat" title="{hover}">no change</span>'
    amount = fixed(size) + " pts" if points else (str(whole(size)) if size >= 10 else fixed(size)) + "%"
    way, arrow = ("up", "▲") if by > 0 else ("down", "▼")
    return (f'<span class="chg {way}" title="{hover}"><span aria-hidden="true">{arrow}</span>'
            f'<span class="sr">{way} </span>{amount}</span>')


def known(reels: list, measure: str, when="total") -> list:
    """This number for every reel that has it."""
    return [r[when][measure] for r in reels if r[when] and r[when][measure] is not None]


def average(numbers: list):
    return mean(numbers) if numbers else None


def country(code: str) -> str:
    if code == "RU":
        return "Russia"  # pycountry has its formal name
    import pycountry
    found = pycountry.countries.get(alpha_2=code)
    return (getattr(found, "common_name", None) or found.name).split(",")[0] if found else code


# ---------------- pieces ----------------
def picture(src: str | None) -> str | None:
    """A saved copy travels with the page itself, because Streamlit can't serve files from docs/."""
    if not (src or "").startswith("covers/"):
        return src
    try:
        return "data:image/jpeg;base64," + base64.b64encode((pictures.COVERS.parent / src).read_bytes()).decode()
    except OSError:  # replaced by a sync a moment ago
        return None


def cell(at: dict | None, measure: str) -> str:
    """One number in a reel's table. ≈ marks the ones worked out from the counts just before and after."""
    if not at:
        return '<span class="na">not captured</span>'
    n = at[measure]
    if n is None:
        return '<span class="na">n/a</span>'
    about = '<span class="na" title="Worked out from the counts just before and after">≈</span>' if at.get("est") else ""
    return about + (pct(n) if measure == "engagement" else fixed(n) + "s" if measure == "watch_s" else short(n))


def line_chart(points: list, label: str, w=520, h=170) -> str:
    left, right, top, bottom = 40, w - 10, 10, h - 24
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys) * .98, max(ys) * 1.02 or 1
    x = lambda v: fixed(left + (v - x0) / ((x1 - x0) or 1) * (right - left))
    y = lambda v: fixed(bottom - (v - y0) / ((y1 - y0) or 1) * (bottom - top))
    line = "L".join(f"{x(a)},{y(b)}" for a, b in points)
    levels = "".join(f'<line x1="{left}" x2="{right}" y1="{y(v)}" y2="{y(v)}" stroke="rgba(211,219,207,.12)"/>'
                     f'<text x="{left - 6}" y="{y(v)}" dy="4" text-anchor="end">{short(v)}</text>' for v in (y0, y0 + .5 * (y1 - y0), y1))
    dots = "".join(f'<circle cx="{x(a)}" cy="{y(b)}" r="2.6" fill="{FERN}"/>' for a, b in points)
    return (f'<svg class="chart" viewBox="0 0 {w} {h}" role="img" aria-label="{label}">{levels}'
            f'<path d="M{line}L{x(x1)},{bottom}L{x(x0)},{bottom}Z" fill="rgba(143,175,120,.10)"/>'
            f'<path d="M{line}" fill="none" stroke="{FERN}" stroke-width="2"/>{dots}</svg>')


class Kit:
    """data: what build_site.collect() gives."""

    def __init__(self, data: dict, contact: str = ""):
        self.data, self.handle, self.now = data, esc(data["profile"]["username"] or ""), time.time()
        self.contact = (f'<a class="contact" href="mailto:{esc(contact)}?subject=Partnership%20with%20%40{self.handle}">'
                        "Contact for partnerships</a>" if contact else "")
        self.audiences = sorted(data["audiences"])
        # Views are the main measure. If Instagram hasn't returned views yet, the pages go by likes.
        self.main = "views" if known(data["reels"], "views") else "likes"
        # Top reels: no photos and no ads. The averages also leave out trial reels, which Instagram only shows to people who don't
        # follow the account.
        self.reels = [r for r in data["reels"] if r["kind"] != "post" and not r["ad"]]
        self.counted = [r for r in self.reels if not r["trial"]]
        self.averages_note = '<p class="note">Averages leave out ads and trial reels.</p>' if any(r["trial"] for r in data["reels"]) else ""

    def age(self, reel) -> float:
        return (self.now - reel["ts"] / 1000) / DAY

    def between(self, reels, youngest, oldest) -> list:
        """Those of these ages, in days."""
        return [r for r in reels if youngest <= self.age(r) <= oldest]

    def period(self, days) -> tuple[list, str, int | None]:
        """The reels behind the averages, what to call them, and how many days they cover. Those under 3 days old are still collecting
        views. With too few reels in a range, the next longer one is used and the label says so."""
        for n in (30, 90):
            if days and n >= days and len(reels := self.between(self.counted, 3, n)) >= FEW:
                return reels, f"last {n} days", n
        return self.between(self.counted, 3, math.inf) or self.counted, "all time", None

    # ---------------- sections ----------------
    def board(self, days) -> str:
        """The six numbers under the time-range switch. days: 30, 90, or None for all time."""
        reels, label, span = self.period(days)
        before = [r for r in self.between(self.counted, span, 2 * span) if self.age(r) > span] if span else []
        main, rates, saved = known(reels, self.main), known(reels, "engagement"), known(reels, "saved")
        tile = lambda value, what, arrow="": f'<div><div class="v">{value}</div>{arrow}<div class="k">{what}</div></div>'
        rate_before = average(known(before, "engagement")) if len(before) >= FEW else None
        views = {30: self.data["views_30d"], 90: self.data["views_90d"], None: self.data["views_all"]}[days]
        return '<div class="board glass six">' + "".join([
            tile(short(median(main) if main else None), f"Typical {self.main} per reel (median), {label}"),
            tile(short(average(main)), f"Average {self.main} per reel, {label}", self.views_change(reels, before, span)),
            tile(pct(average(rates)), f"Engagement rate, {label}",
                 change(average(rates), rate_before, f"vs the {span} days before ({len(before)} reels)", points=True))
            if self.main == "views" else tile(len(reels), f"Reels published, {label}"),
            tile(short(median(saved) if saved else None), f"Typical saves per reel (median), {label}"),
            tile(short(views), f"Views in the last {days} days" if days else "Views, all time"),
            tile(short(max(known(self.reels, self.main), default=0)), f"{self.main.capitalize()} on top reel")]) + "</div>"

    def views_change(self, reels, before, days) -> str:
        """Compared at the same age (first week, else first 24 hours), since newer reels are still collecting views."""
        for when, name in (("week", "First-week"), ("h24", "First-24-hour")):
            now, then = known(reels, "views", when), known(before, "views", when)
            if len(now) >= FEW and len(then) >= FEW:
                return change(mean(now), mean(then), f"{name} views per reel vs the {days} days before ({len(now)} vs {len(then)} reels)")
        return ""

    def audience(self, who: str) -> str:
        """Who the followers or the viewers are."""
        people = self.data["audiences"][who]
        gender, ages = people.get("gender", {}), people.get("age", {})
        women, men = gender.get("F", 0), gender.get("M", 0)
        everyone = sum(gender.values()) or sum(ages.values())
        head = []
        if women + men:
            share = whole(women / (women + men) * 100)
            head.append(f"{share}% women" if share >= 50 else f"{100 - share}% men")
        if ages:
            head.append(f"{whole((ages.get('18-24', 0) + ages.get('25-34', 0)) / sum(ages.values()) * 100)}% aged 18 to 34")
        since = esc(self.data["viewers_since"] or "tracking began")
        lede = (f"Everyone who viewed @{self.handle}'s posts and reels since {since}, added up month by month (Instagram only reports "
                "viewers one month at a time)." if who == "viewers" else "Followers, as reported by Instagram.")

        def bars(rows, total):
            peak = max(n for _, n in rows)
            return '<div class="glass panel bars">' + "".join(
                f'<div class="row"><span class="lbl">{esc(name)}</span><span class="track"><span class="fill" style="width:{n / peak * 100:.1f}%"></span></span>'
                f'<span class="pct">{pct(n / total)}</span></div>' for name, n in rows) + "</div>"

        left = right = ""
        if people.get("country"):  # Instagram lists only the top 45, so the shares are out of everyone
            top = sorted(people["country"].items(), key=lambda c: -c[1])[:5]
            left += "<h3>Top countries</h3>" + bars([(country(code), n) for code, n in top], everyone or sum(people["country"].values()))
        if gender:  # out of those who share one, in whole percents that add up to 100
            said = women + men or sum(gender.values())
            split = [("Women", women / said, MOSS), ("Men", men / said, FERN)]
            rounded = [math.floor(share * 100) for _, share, _ in split]
            for i in sorted((0, 1), key=lambda i: rounded[i] - split[i][1] * 100)[:100 - sum(rounded)]:
                rounded[i] += 1
            of_all = whole(said / sum(gender.values()) * 100)
            left += ('<h3>Gender</h3><div class="glass panel"><div class="split">'
                     + "".join(f'<span style="width:{share * 100:.4f}%;background:{color}"></span>' for _, share, color in split) + '</div><div class="legend">'
                     + "".join(f'<span><i style="background:{color}"></i>{name} {n}%</span>' for (name, _, color), n in zip(split, rounded)) + "</div>"
                     + (f'<p class="note">Out of the {of_all}% who share a gender with Instagram.</p>' if of_all < 100 else "") + "</div>")
        if ages:
            right = "<h3>Age</h3>" + bars(sorted(ages.items()), sum(ages.values()))
        updated = self.data["demo_refreshed"].get(who)
        return ((f'<p class="audline">{", ".join(head)}</p>' if head else "")
                + f'<p class="lede">{lede} Country shares are out of the whole audience; Instagram lists the top 45 countries.</p>'
                + f'<div class="demo-grid"><div class="demo-left">{left}</div><div class="demo-age">{right}</div></div>'
                + (f'<p class="note refreshed">Instagram last updated these numbers on {datetime.fromisoformat(updated):%B %-d, %Y}. '
                   "It recalculates audience breakdowns on its own schedule, usually every few days.</p>" if updated else ""))

    def top_reels(self, days) -> str:
        """The six most viewed, of all time or of the last `days` days."""
        found = [r for r in self.between(self.reels, -math.inf, days or math.inf) if r["total"][self.main] is not None]
        found = sorted(found, key=lambda r: -r["total"][self.main])[:6]
        lede = (f'<p class="lede">Most-{"viewed" if self.main == "views" else "liked"} reels{f" posted in the last {days} days" if days else ""}. '
                "Tap one for its numbers.</p>")
        if not found:
            return lede + f'<p class="lede">No reels posted in the last {days} days.</p>'
        cards = []
        for i, r in enumerate(found):
            total, posted = r["total"], datetime.fromisoformat(r["posted"])
            rate = (pct(total["engagement"]), "engagement") if total["engagement"] is not None else (short(total["comments"]), "comments")
            cards.append(self.card(r, f'<div class="meta"><div><b>{short(total[self.main])}</b><span>{self.main}</span></div>'
                                      f'<div class="end"><b>{rate[0]}</b><span>{rate[1]}</span></div></div>'
                                      f'<div class="t">{esc(r["title"])}, {posted:%b %-d, %Y}</div>', '<span class="badge">Top reel</span>' if i == 0 else ""))
        return lede + '<div class="reels">' + "".join(cards) + "</div>"

    def brand_results(self) -> str:
        """The three sponsored reels with the most views."""
        ads = [r for r in self.data["reels"] if r["ad"] and r["brand"] and r["kind"] != "post" and r["total"][self.main] is not None]
        if not ads:
            return ""
        brands, cards = [r["brand"] for r in ads], []
        for r in sorted(ads, key=lambda r: -r["total"][self.main])[:3]:
            times, total = brands.count(r["brand"]), r["total"]
            when = f"{datetime.fromisoformat(r['posted']):%B %Y}" + (f", one of {times} reels together" if times > 1 else "")
            results = ((short(total[self.main]), self.main), (pct(total["engagement"]), "engagement"), (short(total["saved"]), "saves"))
            cards.append(self.card(r, f'<div class="who"><b>{esc(r["brand"])}</b><span>{when}</span></div><dl>'
                                      + "".join(f"<div><dd>{n}</dd><dt>{what}</dt></div>" for n, what in results) + "</dl>"))
        return ('<p class="lede">Sponsored reels and how they performed. Tap one for its numbers.</p>'
                '<div class="reels results">' + "".join(cards) + "</div>")

    def brand_partnerships(self) -> str:
        """Every brand, names only."""
        names = "".join(f"<li>{esc(b)}</li>" for b in self.data["partners"])
        return f'<p class="lede">Brands @{self.handle} has partnered with.</p><ul class="brands">{names}</ul>' if names else ""

    def work_with_me(self) -> str:
        """What a brand can book, from partners.json."""
        services = "".join(f"<div><dt>{esc(s['name'])}</dt><dd>{esc(s['detail'])}</dd></div>" for s in self.data["services"])
        note = self.data["service_note"]
        if not services and not self.contact:
            return ""
        return ((f'<dl class="services">{services}</dl>' if services else "") + (f'<p class="lede svc-note">{esc(note)}</p>' if note else "") + self.contact)

    def foot(self) -> str:
        counted = max(r["total"]["date"] for r in self.data["reels"])
        return ('<div class="foot">Numbers come from Instagram and update a few times a day. '
                f'Last updated {datetime.fromisoformat(counted):%B %-d, %Y}.</div>')

    # ---------------- reels ----------------
    def card(self, r: dict, inside: str, badge: str = "") -> str:
        """A reel to tap and the pop-up with its numbers. The browser opens it by itself: nothing on the page is reloaded, so a live
        follower count above it keeps running."""
        name, cover = f"reel-{esc(r['id'])}", picture(r["thumb"])
        style = f''' style="--cover:url('{esc(cover.replace("'", "%27"))}')"''' if cover else ""
        return (f'<div{style}><button class="reel" type="button" popovertarget="{name}"><div class="thumb">{badge}</div>'
                f'<div class="card glass">{inside}</div></button>{self.pop_up(r, name)}</div>')

    def pop_up(self, r: dict, name: str) -> str:
        posted = datetime.fromisoformat(r["posted"])
        rows = "".join(f"<tr><th>{label}</th>" + "".join(f"<td>{cell(r[when], measure)}</td>" for when in ("h24", "week", "total")) + "</tr>"
                       for measure, label in MEASURES)
        # A line break in a caption as <br>: an empty line would end the HTML for Streamlit, and what follows would turn into headings and lists
        caption = "<br>".join(esc(r["caption"] or "No caption").splitlines())
        link = f'<a href="{esc(r["link"])}" target="_blank" rel="noopener">Open on Instagram</a>' if r["link"] else ""
        since = f"{self.main.capitalize()} since posting"
        return (f'<div popover id="{name}" class="popup" role="dialog" aria-label="{esc(r["title"])}"><div class="mbar">'
                f'<span>{posted:%A, %B %-d, %Y} at {posted:%-I:%M %p}{", trial reel" if r["trial"] else ""}</span>'
                f'<button class="close" type="button" popovertarget="{name}" popovertargetaction="hide">Close</button></div>'
                f'<div class="mbody"><div class="mhead"><div class="thumb"></div><div><div class="cap">{caption}</div>{link}</div></div>'
                '<table class="ms"><thead><tr><th></th><th>First 24 hours</th><th>First week</th><th>To date</th></tr></thead>'
                f'<tbody>{rows}</tbody></table><p class="note">≈ means there was no count at exactly 24 hours or 7 days, so it\'s worked out from '
                'the counts just before and after. "Not captured" means there was no count close enough, or that moment hasn\'t come yet.</p>'
                + (f"<h3>{since}</h3>{line_chart(r['series'], since)}" if len(r["series"]) > 1 else "") + "</div></div>")
