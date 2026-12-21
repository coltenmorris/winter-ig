"""Check the saved daily totals against Instagram. Works on a copy of the database and saves nothing.
Prints account totals only."""
import os
import shutil
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

os.environ["TZ"] = "America/Los_Angeles"
time.tzset()

import db  # noqa: E402
from ig_client import InstagramClient  # noqa: E402
from sync import get_token, refresh_daily  # noqa: E402

copy = Path(tempfile.mkdtemp()) / "copy.db"
shutil.copy(db.DB_PATH, copy)
db.DB_PATH = copy
conn = db.connect()
c = InstagramClient(get_token())
c.connect()
refresh_daily(conn, c, lambda m: print("CHECK", m))
rows = conn.execute("SELECT captured_date, views, reach, accounts_engaged, total_interactions, follows, unfollows "
                    "FROM account_daily ORDER BY captured_date").fetchall()
for r in rows:
    print("CHECK row", *r)
today = date.today()
first = today - timedelta(days=30)
span = {"metric": "views", "period": "day", "metric_type": "total_value",
        "since": int(time.mktime(datetime(first.year, first.month, first.day).timetuple())),
        "until": int(time.mktime(datetime(today.year, today.month, today.day).timetuple())) - 1}
whole = c._get(f"{c.uid}/insights", span)["data"][0]["total_value"]["value"]
print("CHECK 30 saved days add up to", sum(r[1] for r in rows if first.isoformat() <= r[0] < today.isoformat()),
      "| Instagram's total for the same days", whole)
print("CHECK waiting for another try:", db.get_setting(conn, "daily_recheck") or "none")
