"""Small client for the Instagram API.

Works with both kinds of token Meta hands out:
- Instagram Login tokens (start with "IG") -> graph.instagram.com, account "me"
- Facebook / Unified login tokens (usually "EAA...") -> graph.facebook.com, using the
  Instagram account ID from the last sync, or else found through the token, your Pages or business portfolio
"""
import os
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import requests

IG_HOST = "https://graph.instagram.com"
FB_HOST = "https://graph.facebook.com"
API_VERSION = os.getenv("IG_API_VERSION", "v26.0")

# Metrics we try to pull for every video. Instagram rejects the whole request if
# any one metric is unsupported for that media type, so we fall back to
# requesting them one at a time when that happens.
VIDEO_METRICS = [
    "views",
    "reach",
    "likes",
    "comments",
    "shares",
    "saved",
    "total_interactions",
]
REELS_ONLY_METRICS = [
    "ig_reels_avg_watch_time",      # milliseconds
    "ig_reels_video_view_total_time",  # milliseconds
    "reels_skip_rate",
    "reposts",
]

MEDIA_FIELDS = [
    "id", "caption", "media_type", "media_product_type", "timestamp",
    "permalink", "thumbnail_url", "media_url", "like_count", "comments_count", "is_shared_to_feed",
]
NOT_EVERY_KEY = ("is_shared_to_feed", "media_product_type", "media_url")  # some kinds of access token refuse these


class InstagramError(Exception):
    pass


def midnight(day: date) -> int:
    """The start of a day in Los Angeles, which is how Instagram splits this account's days."""
    return int(datetime(day.year, day.month, day.day, tzinfo=ZoneInfo("America/Los_Angeles")).timestamp())


class InstagramClient:
    def __init__(self, token: str, version: str = API_VERSION, account: str | None = None):
        if not token:
            raise InstagramError("No access token set. Add IG_ACCESS_TOKEN to your .env file.")
        self.token = token
        self.version = version
        self.host = None   # set by connect()
        self.uid = "me"    # Instagram account ID ("me" on graph.instagram.com)
        self.known = account  # the ID found last time
        self.insight_errors: list[str] = []

    def _get(self, path: str, params: dict | None = None, versioned: bool = True, host: str | None = None) -> dict:
        base = host or self.host or IG_HOST
        url = f"{base}/{self.version}/{path}" if versioned else f"{base}/{path}"
        params = dict(params or {})
        params["access_token"] = self.token
        r = requests.get(url, params=params, timeout=30)
        data = r.json() if r.content else {}
        if r.status_code != 200 or "error" in data:
            msg = data.get("error", {}).get("message", r.text)
            raise InstagramError(msg)
        return data

    # ---- connection ----
    def connect(self) -> str:
        """Work out which API this token belongs to and which Instagram account to read."""
        if self.host:
            return self.host
        errors = []
        if self.token.startswith("IG"):
            order = [IG_HOST, FB_HOST]
        else:
            order = [FB_HOST, IG_HOST]
        for host in order:
            try:
                if host == IG_HOST:
                    self._get("me", {"fields": "user_id,username"}, host=IG_HOST)
                    self.host, self.uid = IG_HOST, "me"
                    return host
                self.uid = self._find_fb_ig_account()
                self.host = FB_HOST
                return host
            except InstagramError as e:
                errors.append(f"{host.split('//')[1]}: {e}")
        raise InstagramError("Couldn't connect with this token. " + " | ".join(errors))

    def _find_fb_ig_account(self) -> str:
        tried = []
        # The account read last time: a Unified login token may open it without being able to look it up
        if self.known:
            try:
                return self._get(self.known, {"fields": "id,username"}, host=FB_HOST)["id"]
            except InstagramError as e:
                # Never move on to another account: a key can open several, and their numbers would be mixed up
                raise InstagramError(f"Could not open the saved Instagram account {self.known}: {e}. To read another "
                                     "account on purpose, first remove account_id from the settings in ig_analytics.db.")
        # 0) Page access token (never expires): the Page itself points to its Instagram account
        try:
            pg = self._get("me", {"fields": "instagram_business_account"}, host=FB_HOST)
            if pg.get("instagram_business_account", {}).get("id"):
                return pg["instagram_business_account"]["id"]
        except InstagramError as e:
            tried.append(f"page: {e}")
        # 1) Token issued directly for the Instagram account
        try:
            me = self._get("me", {"fields": "id,username"}, host=FB_HOST)
            if me.get("username"):
                return me["id"]
        except InstagramError as e:
            tried.append(f"account: {e}")
        # Unified login token: "me" is a technical user, and the accounts shared with it are listed here
        try:
            shared = self._get("me/assigned_instagram_accounts", host=FB_HOST).get("data", [])
            if shared:
                return shared[0]["id"]
        except InstagramError as e:
            tried.append(f"shared accounts: {e}")
        # 2) Instagram account linked to one of your Facebook Pages (needs pages_show_list)
        try:
            pages = self._get("me/accounts", {"fields": "instagram_business_account{id,username}"}, host=FB_HOST)
            for p in pages.get("data", []):
                if p.get("instagram_business_account"):
                    return p["instagram_business_account"]["id"]
        except InstagramError as e:
            tried.append(f"pages: {e}")
        # 3) Instagram account in your business portfolio (needs business_management)
        try:
            biz = self._get("me/businesses", {"fields": "instagram_business_accounts{id,username},"
                                                       "owned_instagram_accounts{id,username}"}, host=FB_HOST)
            for b in biz.get("data", []):
                for key in ("instagram_business_accounts", "owned_instagram_accounts"):
                    accts = b.get(key, {}).get("data", [])
                    if accts:
                        return accts[0]["id"]
        except InstagramError as e:
            tried.append(f"business portfolio: {e}")
        raise InstagramError("No Instagram account reachable with this token ("
                             + "; ".join(tried) + "). " + self._permission_report())

    def permission_report(self) -> str:
        return self._permission_report() if self.host == FB_HOST else ""

    def _permission_report(self) -> str:
        try:
            perms = self._get("me/permissions", host=FB_HOST).get("data", [])
            granted = sorted(p["permission"] for p in perms if p.get("status") == "granted")
        except InstagramError:
            return ""
        needed = ["instagram_basic", "instagram_manage_insights"]
        missing = [p for p in needed if p not in granted]
        out = f"Granted permissions: {', '.join(granted) or 'none'}."
        if missing:
            out += f" Missing: {', '.join(missing)}."
        return out

    # ---- account ----
    def me(self) -> dict:
        self.connect()
        base = "username,followers_count,follows_count,media_count"
        try:
            d = self._get(self.uid, {"fields": base + ",name,biography,profile_picture_url"})
        except InstagramError:
            d = self._get(self.uid, {"fields": base})
        d["api"] = "Instagram Login" if self.host == IG_HOST else "Facebook/Unified login"
        return d

    def account_day(self, day) -> dict:
        """Account-wide totals (reach, views, accounts engaged, interactions, follows and unfollows)
        for one past day. `day` is a date in the local (Pacific) time zone.
        The window ends one second before midnight: Instagram counts whole days, so a window that
        touches the next midnight (or has no window at all) also adds in the next day."""
        window = {"period": "day", "metric_type": "total_value",
                  "since": midnight(day), "until": midnight(day + timedelta(days=1)) - 1}
        out = {}
        for m in ["reach", "views", "accounts_engaged", "total_interactions"]:
            try:
                r = self._get(f"{self.uid}/insights", {"metric": m, **window})
                out[m] = r["data"][0]["total_value"]["value"]
            except (InstagramError, KeyError, IndexError):
                pass
        try:
            r = self._get(f"{self.uid}/insights", {"metric": "follows_and_unfollows", "breakdown": "follow_type", **window})
            got = {x["dimension_values"][0]: x["value"] for x in r["data"][0]["total_value"]["breakdowns"][0]["results"]}
            if got:  # Instagram labels follows FOLLOWER and unfollows NON_FOLLOWER
                out["follows"], out["unfollows"] = got.get("FOLLOWER", 0), got.get("NON_FOLLOWER", 0)
        except (InstagramError, KeyError, IndexError):
            pass  # not ready yet (it can take a day), asked again at the next sync
        return out

    def account_total(self, metric: str, days: int = 30, today=None):
        """Account-wide total of a count that adds up (like views) for the last `days` full days, yesterday
        included. Instagram counts every day whose midnight falls inside the window, and allows at most 30
        days per request, so the days are asked for in blocks of up to four weeks that never share a day."""
        end = today or date.today()
        start, total = end - timedelta(days=days), 0
        while start < end:
            stop = min(end, start + timedelta(days=28))
            r = self._get(f"{self.uid}/insights", {"metric": metric, "period": "day", "metric_type": "total_value",
                                                   "since": midnight(start), "until": midnight(stop) - 1})
            total += r["data"][0]["total_value"]["value"] or 0
            start = stop
        return total

    def demographics(self, metric: str = "follower_demographics", timeframe: str = "this_month") -> dict:
        """Audience breakdowns by age, gender, country, city. Needs 100+ followers.
        metric: follower_demographics, reached_audience_demographics (viewers) or engaged_audience_demographics."""
        out = {}
        for b in ["age", "gender", "country", "city"]:
            try:
                resp = self._get(f"{self.uid}/insights", {
                    "metric": metric, "period": "lifetime",
                    "metric_type": "total_value", "timeframe": timeframe, "breakdown": b})
                rows = resp["data"][0]["total_value"]["breakdowns"][0]["results"]
                out[b] = {r["dimension_values"][0]: r["value"] for r in rows}
            except (InstagramError, KeyError, IndexError):
                pass
        return out

    # ---- media ----
    def list_media(self, limit: int | None = None) -> list[dict]:
        self.connect()
        fields = list(MEDIA_FIELDS)
        items: list[dict] = []
        while True:
            try:
                page = self._get(f"{self.uid}/media", {"fields": ",".join(fields), "limit": 50})
                break
            except InstagramError as e:
                # Ask again without the details this kind of token refuses: the ones named, else all of them.
                extra = [f for f in NOT_EVERY_KEY if f in fields]
                refused = [f for f in extra if f in str(e)] or (extra if "nonexisting field" in str(e).lower() else [])
                if not refused:
                    raise
                fields = [f for f in fields if f not in refused]
        while True:
            items.extend(page.get("data", []))
            if limit and len(items) >= limit:
                return items[:limit]
            nxt = page.get("paging", {}).get("next")
            if not nxt:
                return items
            r = requests.get(nxt, timeout=30)
            page = r.json()
            if "error" in page:
                raise InstagramError(page["error"].get("message"))

    def media_insights(self, media_id: str, is_reel: bool) -> dict:
        metrics = VIDEO_METRICS + (REELS_ONLY_METRICS if is_reel else [])
        try:
            return self._parse(self._get(f"{media_id}/insights", {"metric": ",".join(metrics)}))
        except InstagramError:
            # Fall back to one metric at a time so one bad metric doesn't lose the rest.
            out = {}
            for m in metrics:
                try:
                    out.update(self._parse(self._get(f"{media_id}/insights", {"metric": m})))
                except InstagramError as e:
                    self.insight_errors.append(f"{m}: {e}")
            return out

    # ---- stories (Instagram only lists stories that are live, and keeps their stats for 24 hours) ----
    STORY_FIELDS = "id,media_type,media_product_type,timestamp,permalink,thumbnail_url,media_url,caption"
    STORY_METRICS = ["views", "reach", "replies", "shares", "total_interactions", "follows", "profile_visits"]
    NAV_KEYS = {"tap_forward": "taps_forward", "tap_back": "taps_back", "tap_exit": "exits", "swipe_forward": "swipe_forward"}

    def list_stories(self) -> list[dict]:
        self.connect()
        return self._get(f"{self.uid}/stories", {"fields": self.STORY_FIELDS}).get("data", [])

    def story_insights(self, story_id: str) -> dict:
        try:
            out = self._parse(self._get(f"{story_id}/insights", {"metric": ",".join(self.STORY_METRICS)}))
        except InstagramError:
            out = {}
            for m in self.STORY_METRICS:
                try:
                    out.update(self._parse(self._get(f"{story_id}/insights", {"metric": m})))
                except InstagramError as e:
                    self.insight_errors.append(f"story {m}: {e}")
        # Taps forward/back, exits and swipes to the next account
        try:
            resp = self._get(f"{story_id}/insights", {"metric": "navigation", "breakdown": "story_navigation_action_type"})
            for row in resp.get("data", []):
                tv = row.get("total_value") or {}
                out["navigation"] = tv.get("value")
                for b in tv.get("breakdowns", []):
                    for res in b.get("results", []):
                        key = self.NAV_KEYS.get(str((res.get("dimension_values") or [""])[0]).lower())
                        if key:
                            out[key] = res.get("value")
        except InstagramError as e:
            self.insight_errors.append(f"story navigation: {e}")
        return out

    @staticmethod
    def _parse(resp: dict) -> dict:
        out = {}
        for row in resp.get("data", []):
            if row.get("values"):
                out[row["name"]] = row["values"][0].get("value")
            elif row.get("total_value"):
                out[row["name"]] = row["total_value"].get("value")
        return out

    # ---- token ----
    def refresh_token(self) -> str:
        """Extend the long-lived token another 60 days. Token must be at least 24h old."""
        self.connect()
        if self.host != IG_HOST:
            raise InstagramError("automatic refresh only works for Instagram Login tokens; "
                                 "generate a new token in the Meta dashboard before it expires")
        data = self._get("refresh_access_token", {"grant_type": "ig_refresh_token"}, versioned=False, host=IG_HOST)
        self.token = data["access_token"]
        return self.token
