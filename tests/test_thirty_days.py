"""Views in the last 30 days, 90 days and all time: every full day counted once."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

import ig_client
import sync

LA = ZoneInfo("America/Los_Angeles")


class DayCounter(ig_client.InstagramClient):
    """Counts the way Instagram does: every Pacific day whose midnight falls inside the window counts whole.
    A window longer than 30 days is refused."""

    def __init__(self, today, per_day):
        super().__init__("IGtest")
        self.today, self.per_day = today, per_day

    def _get(self, path, params=None, **kw):
        since, until = params["since"], params["until"]
        if until - since > 30 * 86400:
            raise ig_client.InstagramError("There cannot be more than 30 days between since and until")
        total, d = 0, date(2026, 1, 1)
        while d <= self.today:
            if since <= datetime(d.year, d.month, d.day, tzinfo=LA).timestamp() <= until:
                total += self.per_day(d)
            d += timedelta(days=1)
        return {"data": [{"total_value": {"value": total}}]}


@pytest.mark.parametrize("today", [date(2026, 12, 22), date(2026, 11, 20), date(2027, 3, 20)])  # clocks change in the last two
@pytest.mark.parametrize("days", [30, 90, 190])
def test_the_total_is_the_sum_of_the_last_full_days(today, days):
    per_day = lambda d: 1000 + d.toordinal() % 97
    want = sum(per_day(today - timedelta(days=b)) for b in range(1, days + 1) if today - timedelta(days=b) >= date(2026, 1, 1))
    assert DayCounter(today, per_day).account_total("views", days, today=today) == want


def test_all_time_starts_on_the_day_the_account_was_made(instagram, conn, monkeypatch):
    monkeypatch.setenv("ACCOUNT_CREATED", "June 15th, 2026")
    asked = {}
    instagram.account_total = lambda metric, days=30: asked.setdefault((metric, days), 1)
    sync.run_sync(log=lambda *_: None)
    assert ("views", (date.today() - date(2026, 6, 15)).days) in asked
