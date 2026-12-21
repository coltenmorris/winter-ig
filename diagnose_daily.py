"""How many followers did Instagram count per day? Read-only; prints account totals only."""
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


today = date.today()
print("DIAG now", datetime.now().strftime("%Y-%m-%d %H:%M"), "followers", c.me().get("followers_count"))
try:
    r = c._get(f"{c.uid}/insights", {"metric": "follower_count", "period": "day",
                                     "since": midnight(today - timedelta(days=28)), "until": midnight(today)})
    for v in r["data"][0]["values"]:
        print("DIAG follower_count", v)
except (InstagramError, KeyError, IndexError) as e:
    print("DIAG follower_count FAIL", str(e)[:150])


def net(a, b):
    try:
        r = c._get(f"{c.uid}/insights", {"metric": "follows_and_unfollows", "period": "day", "metric_type": "total_value",
                                         "breakdown": "follow_type", "since": a, "until": b})
        return {x["dimension_values"][0]: x["value"] for x in r["data"][0]["total_value"]["breakdowns"][0]["results"]}
    except (InstagramError, KeyError, IndexError) as e:
        return f"FAIL {str(e)[:100]}"


for back in range(0, 16):
    d = today - timedelta(days=back)
    print("DIAG net", d, net(midnight(d), midnight(d + timedelta(days=1)) - 1))
print("DIAG 7 full days", net(midnight(today - timedelta(days=7)), midnight(today) - 1))
