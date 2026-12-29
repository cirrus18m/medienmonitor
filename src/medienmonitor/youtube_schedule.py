"""When is the next YouTube fetch due? Depends on the last successful fetch, not on the
hour of the run: GitHub starts scheduled runs late or not at all.

The file holds only the time of the fetch, no data from the YouTube API.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

# 3 hours minus 10 minutes: an hourly run that starts a little early still counts, else
# the fetch would slip to the fourth hour.
MIN_INTERVAL = timedelta(hours=2, minutes=50)
FIELD = "letzter_erfolg"


def last_success(path: Path) -> datetime | None:
    """Time of the last successful fetch; None if the file is missing or unreadable."""
    try:
        value = datetime.fromisoformat(json.loads(path.read_text(encoding="utf-8"))[FIELD])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def is_due(path: Path, now: datetime) -> bool:
    last = last_success(path)
    # a time in the future is wrong and must not block the fetch
    return last is None or last > now or now - last >= MIN_INTERVAL


def mark_success(path: Path, now: datetime) -> None:
    path.write_text(json.dumps({FIELD: now.isoformat(timespec="seconds")}) + "\n", "utf-8")
