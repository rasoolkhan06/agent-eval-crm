"""Single source of "now" so runs can be made fully reproducible.

All timestamps are stored as naive datetimes in UTC (the server's own time zone does
not matter); the UI converts them to the viewer's local time.

Set SANDBOX_FROZEN_TIME=2026-11-20T09:00:00 (read as UTC) to freeze timestamps on
new rows. A value with an offset, e.g. 2026-11-20T14:30:00+05:30, is converted to UTC.
"""

import os
from datetime import UTC, datetime


def now() -> datetime:
    frozen = os.environ.get("SANDBOX_FROZEN_TIME")
    if frozen:
        value = datetime.fromisoformat(frozen)
        if value.tzinfo is not None:
            value = value.astimezone(UTC).replace(tzinfo=None)
        return value
    return datetime.now(UTC).replace(tzinfo=None, microsecond=0)
