"""Which request gives one day's account views? Compares ways of asking Instagram for a single day,
and the sum of single days with the 30-day total. Read-only; prints account totals only."""
import os
import time
from datetime import date, datetime, timedelta

os.environ["TZ"] = "America/Los_Angeles"
time.tzset()

from ig_client import InstagramClient, InstagramError  # noqa: E402
from sync import get_token  # noqa: E402

c = InstagramClient(get_token())
c.connect()


def midnight(d):
    return int(time.mktime(datetime(d.year, d.month, d.day).timetuple()))


def ask(metric="views", **window):
    try:
        r = c._get(f"{c.uid}/insights", {"metric": metric, "period": "day", "metric_type": "total_value", **window})
        return r["data"][0]["total_value"]["value"]
    except (InstagramError, KeyError, IndexError) as e:
        return f"FAIL {str(e)[:90]}"


today = date.today()
print("now", datetime.now().strftime("%Y-%m-%d %H:%M"), "| no window:", ask(),
      "| yesterday 00:00 to now:", ask(since=midnight(today - timedelta(days=1)), until=int(time.time())))
print("today so far:", ask(since=midnight(today), until=int(time.time())))
total = 0
for back in range(1, 31):
    d = today - timedelta(days=back)
    a, b = midnight(d), midnight(d + timedelta(days=1))
    one = ask(since=a, until=b - 1)
    total += one if isinstance(one, int) else 0
    print(d, "| to 23:59:59:", one, "| to next 00:00:", ask(since=a, until=b),
          "| 1 min to 1 hr before midnight:", ask(since=a + 60, until=b - 3600) if back <= 4 else "")
print("sum of 30 single days (to 23:59:59):", total)
first, last = midnight(today - timedelta(days=30)), midnight(today)
print("same 30 days in one request, to 23:59:59:", ask(since=first, until=last - 1), "| to 00:00:", ask(since=first, until=last))
print("last 30 x 24h, as the site asks:", c.account_total("views", 30))
print("two 15-day halves:", ask(since=first, until=first + 15 * 86400 - 1), ask(since=first + 15 * 86400, until=last - 1))
