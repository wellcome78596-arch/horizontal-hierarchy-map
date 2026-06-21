from __future__ import annotations

from datetime import datetime, timedelta, timezone


TAIPEI_TZ = timezone(timedelta(hours=8))


def timezone_from_offset(offset_hours: float = 8) -> timezone:
    return timezone(timedelta(hours=offset_hours))


def now_utc8() -> datetime:
    return datetime.now(TAIPEI_TZ)


def now_in_timezone(offset_hours: float = 8) -> datetime:
    return datetime.now(timezone_from_offset(offset_hours))


def timezone_label(offset_hours: float = 8) -> str:
    sign = "+" if offset_hours >= 0 else "-"
    value = abs(offset_hours)
    if float(value).is_integer():
        return f"UTC{sign}{int(value)}"
    hours = int(value)
    minutes = int(round((value - hours) * 60))
    return f"UTC{sign}{hours}:{minutes:02d}"


def format_display_time(dt: datetime | None = None, offset_hours: float = 8) -> str:
    dt = dt or now_in_timezone(offset_hours)
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def format_filename_time(dt: datetime | None = None, offset_hours: float = 8) -> str:
    dt = dt or now_in_timezone(offset_hours)
    return dt.strftime("%Y-%m-%d_%H-%M-%S")


def timestamp_with_zone(dt: datetime | None = None, offset_hours: float = 8) -> str:
    return f"{format_display_time(dt, offset_hours)} {timezone_label(offset_hours)}"
