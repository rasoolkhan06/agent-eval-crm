"""Single source of "now" so runs can be made fully reproducible.

Set SANDBOX_FROZEN_TIME=2026-11-20T09:00:00 to freeze timestamps on new rows.
"""

import os
from datetime import datetime


def now() -> datetime:
    frozen = os.environ.get("SANDBOX_FROZEN_TIME")
    if frozen:
        return datetime.fromisoformat(frozen)
    return datetime.now().replace(microsecond=0)
