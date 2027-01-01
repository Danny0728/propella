"""Months are counted in the business's own timezone, while timestamps are stored in UTC."""
import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

BUSINESS_TIMEZONE = ZoneInfo(os.getenv("BUSINESS_TIMEZONE") or "Asia/Kolkata")


def local_month() -> str:
    return datetime.now(BUSINESS_TIMEZONE).strftime("%Y-%m")


def day_start_utc(day: str) -> str:
    """Local midnight of YYYY-MM-DD, in the format timestamps are stored in."""
    local = datetime.fromisoformat(day).replace(tzinfo=BUSINESS_TIMEZONE)
    return local.astimezone(timezone.utc).replace(tzinfo=None).isoformat()
