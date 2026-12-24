// Shared helpers for both pages. Data comes from data.js (window.DATA), rebuilt at every sync.
const D = window.DATA;
// Deals links only show on devices that have unlocked the deals pages; brands viewing the media kit don't see them.
try { if (localStorage.getItem("deals-key")) document.querySelectorAll("nav.top a.priv").forEach(a => { a.hidden = false; }); } catch (e) {}
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = n => {
  if (n === null || n === undefined || Number.isNaN(n)) return "n/a";
  const a = Math.abs(n);  // each limit is where the shorter form would round up to the next one
  if (a >= 999500) return (n / 1e6).toFixed(1).replace(/\.0$/, "") + "M";
  if (a >= 99950) return Math.round(n / 1e3) + "K";
  if (a >= 999.5) return (n / 1e3).toFixed(1).replace(/\.0$/, "") + "K";
  return Math.round(n).toLocaleString();
};
const pct = n => (n === null || n === undefined) ? "n/a" : (n * 100).toFixed(1) + "%";
// The middle value: half the reels did better, half did worse. One viral reel can't pull it up.
const median = a => { const s = [...a].sort((x, y) => x - y), m = s.length >> 1; return !s.length ? null : s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
const dt = s => new Date(s);
const fmtDate = (s, o) => dt(s).toLocaleDateString("en-US", o || { month: "short", day: "numeric" });
const fmtTime = s => dt(s).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });

// Views are the main measure; if Instagram hasn't returned views yet, fall back to likes.
const HAS_VIEWS = D.reels.some(r => r.total && r.total.views != null);
const MAIN = HAS_VIEWS ? "views" : "likes";
const MAIN_LABEL = HAS_VIEWS ? "views" : "likes";
// Reels that count in the averages: no photos, no tagged ads, and no trial reels, which Instagram only shows
// to people who don't follow the account.
const counts = r => r.kind !== "post" && !r.ad && !r.trial;
// The reels behind the averages for a time range ("30", "90" or "all"), without those under 3 days old, which are
// still collecting views. With fewer than 3 reels in a range, the next longer one is used and the label says so.
function averagePool(w) {
  const all = D.reels.filter(counts), done = all.filter(r => ageDays(r) >= 3);
  for (const days of [30, 90].filter(n => n >= +w)) {
    const reels = done.filter(r => ageDays(r) <= days);
    if (reels.length >= 3) return { reels, label: `last ${days} days`, days };
  }
  return { reels: done.length ? done : all, label: "all time", days: null };
}
const headlinePool = () => averagePool("90");  // the averages both pages open with
const AVERAGES_NOTE = D.reels.some(r => r.trial) ? '<p class="note">Averages leave out ads and trial reels.</p>' : "";
// ---------- change vs the previous period ("▲ 12%") ----------
// Reels from the window just before the current one: for "last 30 days", reels 31-60 days old.
function prevPool(w) {
  const n = +w; if (!n) return [];
  return D.reels.filter(r => counts(r) && ageDays(r) > n && ageDays(r) <= 2 * n);
}
// pts: show the difference in percentage points (for rates like engagement) instead of a % change.
function chg(cur, prev, what, { pts = false } = {}) {
  if (cur == null || prev == null || !isFinite(cur) || !isFinite(prev) || (!pts && prev === 0)) return "";
  const d = pts ? (cur - prev) * 100 : (cur - prev) / Math.abs(prev) * 100, a = Math.abs(d);
  const txt = pts ? a.toFixed(1) + " pts" : (a >= 10 ? Math.round(a) : a.toFixed(1)) + "%";
  if (a < 0.05) return `<span class="chg flat" title="${esc(what)}">no change</span>`;
  const up = d > 0;
  return `<span class="chg ${up ? "up" : "down"}" title="${esc(what)}"><span aria-hidden="true">${up ? "▲" : "▼"}</span>` +
    `<span class="sr">${up ? "up" : "down"} </span>${txt}</span>`;
}
// Views change between two sets of reels, compared at the same age (first week, else first 24 hours),
// since newer reels are still collecting views. Nothing when either side has fewer than 3 to compare.
function viewsChg(cur, prev, w) {
  const avg = a => a.reduce((s, x) => s + x, 0) / a.length;
  for (const [k, name] of [["week", "First-week"], ["h24", "First-24-hour"]]) {
    const a = cur.map(r => r[k] && r[k].views).filter(v => v != null), b = prev.map(r => r[k] && r[k].views).filter(v => v != null);
    if (a.length >= 3 && b.length >= 3)
      return chg(avg(a), avg(b), `${name} views per reel vs the ${w} days before (${a.length} vs ${b.length} reels)`);
  }
  return "";
}
// Followers about n days before the latest count, or null if the history doesn't go back that far.
function followersAgo(n) {
  const f = D.followers || []; if (f.length < 2) return null;
  const last = f[f.length - 1], cut = new Date(Date.parse(last.date) - n * 864e5).toISOString().slice(0, 10);
  let base = null; for (const x of f) if (x.date <= cut) base = x;
  return base;
}
// Age in days from the real posting moment, independent of the viewer's time zone.
const ageDays = r => (Date.now() - (r.ts ?? Date.parse(r.posted))) / 864e5;
// Render a long list showing only the first few rows, with a Show more / Show less button after it.
function showFew(el, rows, { head = "", n = 5, empty = "" } = {}) {
  let btn = document.getElementById(el.id + "-more");
  if (!btn) { btn = document.createElement("button"); btn.id = el.id + "-more"; btn.className = "more"; el.after(btn); }
  let open = false;
  const draw = () => {
    el.innerHTML = rows.length ? head + (open ? rows : rows.slice(0, n)).join("") : empty;
    btn.hidden = rows.length <= n;
    btn.textContent = open ? "Show less" : `Show ${rows.length - n} more`;
    btn.setAttribute("aria-expanded", open);
  };
  btn.onclick = () => { open = !open; draw(); if (!open) el.scrollIntoView({ block: "nearest" }); };
  draw();
}
const val = (r, k = MAIN) => (r.total && r.total[k] != null) ? r.total[k] : null;

const thumb = (r, badge = "") =>
  `<div class="thumb">${r.thumb ? `<img src="${esc(r.thumb)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">` : ""}${badge}</div>`;
// A story's picture. The words sit behind it and show when there is none, or when it doesn't load.
const picture = (src, cls) =>
  `<div class="thumb ${cls}"><span class="nopic">No picture</span>${src ? `<img src="${esc(src)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">` : ""}</div>`;

// One shade of the posting-time grid, 0 (lowest) to 1 (highest), with a text color that can be read on it.
function heat(t) {
  const hex = c => [1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16)), lo = hex("#1E2923"), hi = hex("#8FAF78");
  const mix = lo.map((v, i) => Math.round(v + (hi[i] - v) * (.1 + .9 * t)));
  const light = rgb => rgb.map(v => v / 255).map(v => v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4).reduce((s, v, i) => s + v * [.2126, .7152, .0722][i], 0);
  const contrast = c => { const [a, b] = [light(mix), light(hex(c))].sort((x, y) => y - x); return (a + .05) / (b + .05); };
  return ["#" + mix.map(v => v.toString(16).padStart(2, "0")).join(""), ["#D3DBCF", "#0E1411", "#FFFFFF", "#000000"].find(c => contrast(c) >= 4.5)];
}

function mark(nav) {
  const n = document.querySelector("nav.top"); if (n && D.profile.username) n.dataset.handle = "@" + D.profile.username;
  document.querySelectorAll("nav.top a").forEach(a => { if (a.dataset.p === nav) a.setAttribute("aria-current", "page"); });
}

// ---------- small SVG charts ----------
function lineChart(points, { w = 520, h = 200, area = true, label = "" } = {}) {
  if (points.length < 2) return `<p class="lede">Trends appear after a few daily syncs.</p>`;
  const pad = { l: 40, r: 10, t: 10, b: 24 };
  const xs = points.map(p => p[0]), ys = points.map(p => p[1]);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys) * 0.98, y1 = Math.max(...ys) * 1.02 || 1;
  const X = x => pad.l + (x - x0) / ((x1 - x0) || 1) * (w - pad.l - pad.r);
  const Y = y => h - pad.b - (y - y0) / ((y1 - y0) || 1) * (h - pad.t - pad.b);
  const d = points.map((p, i) => `${i ? "L" : "M"}${X(p[0]).toFixed(1)},${Y(p[1]).toFixed(1)}`).join("");
  const grid = [0, .5, 1].map(f => { const v = y0 + f * (y1 - y0); return `<line x1="${pad.l}" x2="${w - pad.r}" y1="${Y(v)}" y2="${Y(v)}" stroke="rgba(211,219,207,.12)"/><text x="${pad.l - 6}" y="${Y(v) + 4}" text-anchor="end">${fmt(v)}</text>`; }).join("");
  const fill = area ? `<path d="${d}L${X(x1)},${h - pad.b}L${X(x0)},${h - pad.b}Z" fill="rgba(143,175,120,.10)"/>` : "";
  return `<svg class="chart" viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(label)}">${grid}${fill}<path d="${d}" fill="none" stroke="#8FAF78" stroke-width="2"/>
    ${points.map(p => `<circle cx="${X(p[0])}" cy="${Y(p[1])}" r="2.6" fill="#8FAF78"/>`).join("")}</svg>`;
}

// ---------- reel detail ----------
const MS = [["views", "Views"], ["reach", "Accounts reached"], ["likes", "Likes"], ["comments", "Comments"],
  ["shares", "Shares"], ["saved", "Saves"], ["engagement", "Engagement rate"], ["watch_s", "Avg watch time"]];

function cell(s, k) {
  if (!s) return `<span class="na">not captured</span>`;
  const v = s[k];
  if (v === null || v === undefined) return `<span class="na">n/a</span>`;
  const est = s.est ? `<span class="na" title="Worked out from the counts just before and after">≈</span>` : "";
  if (k === "engagement") return est + pct(v);
  if (k === "watch_s") return est + v.toFixed(1) + "s";
  return est + fmt(v);
}

function openReel(id) {
  const r = D.reels.find(x => x.id === id);
  if (!r) return;
  let dlg = document.getElementById("reel");
  if (!dlg) {
    dlg = document.createElement("dialog"); dlg.id = "reel"; document.body.appendChild(dlg);
    dlg.addEventListener("click", e => { if (e.target === dlg) dlg.close(); });
  }
  const rows = MS.map(([k, l]) => `<tr><th>${l}</th><td>${cell(r.h24, k)}</td><td>${cell(r.week, k)}</td><td>${cell(r.total, k)}</td></tr>`).join("");
  dlg.innerHTML = `<div class="mbar"><span>${fmtDate(r.posted, { weekday: "long", month: "long", day: "numeric", year: "numeric" })} at ${fmtTime(r.posted)}${r.trial ? ", trial reel" : ""}</span>
    <button class="close" onclick="this.closest('dialog').close()">Close</button></div>
  <div class="mbody">
    <div class="mhead">${thumb(r)}<div>
      <div class="cap">${esc(r.caption || "No caption")}</div>
      ${r.link ? `<a href="${esc(r.link)}" target="_blank" rel="noopener">Open on Instagram</a>` : ""}
    </div></div>
    <table class="ms"><thead><tr><th></th><th>First 24 hours</th><th>First week</th><th>To date</th></tr></thead><tbody>${rows}</tbody></table>
    <p class="note">≈ means there was no count at exactly 24 hours or 7 days, so it's worked out from the counts just before and after.
      "Not captured" means there was no count close enough, or that moment hasn't come yet.</p>
    ${r.series.length > 1 ? `<h3 style="margin-top:18px">${HAS_VIEWS ? "Views" : "Likes"} since posting</h3>` + lineChart(r.series, { h: 170, label: `${HAS_VIEWS ? "Views" : "Likes"} since posting` }) : ""}
  </div>`;
  dlg.showModal();
  dlg.scrollTop = 0;  // the reel opened before may have been scrolled
}

// Section wheel (analytics page): the page's headings on a dial at the left, like a document outline.
// Scrolling the page turns it; spinning it (scroll, drag or swipe) or tapping a heading moves the page.
// Smaller screens have no room beside the page, so a button at the bottom left opens it.
function sectionWheel() {
  const hs = [...document.querySelectorAll(".wrap h2")];
  if (hs.length < 3) return;
  const slug = t => t.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  hs.forEach(h => { if (!h.id) h.id = slug(h.textContent); });
  const nav = document.createElement("nav"); nav.className = "wheel"; nav.setAttribute("aria-label", "Sections");
  nav.innerHTML = `<button type="button" class="wheel-btn" aria-expanded="false" aria-controls="wheel-dial"><span class="sr">Jump to a section. Now at: </span><span class="wheel-now"></span></button>
    <div class="wheel-dial" id="wheel-dial"><div class="wheel-list">${hs.map(h => `<a href="#${h.id}">${esc(h.textContent)}</a>`).join("")}</div></div>`;
  document.body.append(nav); document.body.classList.add("has-wheel");
  const btn = nav.querySelector("button"), now = nav.querySelector(".wheel-now"), dial = nav.querySelector(".wheel-list"), links = [...dial.children];
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches, how = calm ? "auto" : "smooth";
  const ROW = () => links[0].offsetHeight || 40;
  let cur = -1, spinning = false, jumping = false, spinT, pageT;

  // Tilt and fade each heading by how far it is from the middle of the dial
  const tilt = () => links.forEach((a, i) => { const d = i - dial.scrollTop / ROW(), n = Math.min(Math.abs(d), 5);
    a.style.opacity = Math.max(1 - n * .12, .45);
    a.style.transform = calm ? "" : `perspective(420px) rotateX(${Math.max(-60, Math.min(60, d * -13))}deg) scale(${1 - n * .035})`; });
  const show = i => { if (i === cur) return; cur = i; now.textContent = links[i].textContent;
    links.forEach((a, j) => j === i ? a.setAttribute("aria-current", "true") : a.removeAttribute("aria-current")); };
  const turnTo = (i, b = how) => dial.scrollTo({ top: i * ROW(), behavior: b });
  // While the page travels to a section, headings passed on the way must not turn the dial back
  const settle = () => { clearTimeout(pageT); pageT = setTimeout(() => { jumping = false; }, 160); };
  const go = i => { show(i); jumping = true; hs[i].scrollIntoView({ behavior: how, block: "start" }); settle();
    history.replaceState(null, "", "#" + hs[i].id); };

  const follow = () => { if (jumping) return settle(); if (spinning) return;
    let i = 0; hs.forEach((h, j) => { if (h.getBoundingClientRect().top < innerHeight * .35) i = j; });
    if (i !== cur) { show(i); turnTo(i); } };
  addEventListener("scroll", follow, { passive: true });

  const spun = () => { clearTimeout(spinT); spinT = setTimeout(() => { if (!spinning) return; spinning = false;
    const i = Math.max(0, Math.min(links.length - 1, Math.round(dial.scrollTop / ROW()))); if (i !== cur) go(i); }, 170); };
  ["wheel", "touchmove"].forEach(t => dial.addEventListener(t, () => { spinning = true; spun(); }, { passive: true }));
  dial.addEventListener("scroll", () => { tilt(); if (spinning) spun(); }, { passive: true });
  // Drag with a mouse (touch screens scroll the dial themselves)
  let drag = null, dragged = false;
  dial.addEventListener("pointerdown", e => { if (e.pointerType === "mouse" && e.button === 0) { drag = { y: e.clientY, top: dial.scrollTop }; dragged = false; } });
  addEventListener("pointermove", e => { if (!drag) return; const dy = e.clientY - drag.y;
    if (Math.abs(dy) > 4) { dragged = spinning = true; dial.classList.add("dragging"); }
    if (dragged) dial.scrollTop = drag.top - dy; });
  addEventListener("pointerup", () => { if (!drag) return; drag = null; dial.classList.remove("dragging"); if (dragged) spun(); });
  dial.addEventListener("dragstart", e => e.preventDefault());

  const open = on => { nav.classList.toggle("open", on); btn.setAttribute("aria-expanded", String(on)); if (on) { turnTo(cur, "auto"); tilt(); } };
  dial.addEventListener("click", e => { const a = e.target.closest("a"); if (!a) return; e.preventDefault();
    if (dragged) { dragged = false; return; }
    const i = links.indexOf(a); spinning = false; turnTo(i); go(i); open(false); });
  btn.addEventListener("click", () => open(!nav.classList.contains("open")));
  document.addEventListener("click", e => { if (!nav.contains(e.target)) open(false); });
  document.addEventListener("keydown", e => { if (e.key === "Escape" && nav.classList.contains("open")) { open(false); btn.focus(); } });
  addEventListener("resize", () => { turnTo(cur, "auto"); tilt(); });
  follow(); tilt();
}
