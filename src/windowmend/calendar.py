"""Gregorian partition grids; internal timestamps are integer hours since the UTC epoch."""
from datetime import date, timedelta
import re

EPOCH = date(1970, 1, 1)
GRAINS = ("hour", "day", "week", "month")
STAMP = re.compile(r"(\d{4})-(\d\d)-(\d\d)(?:T(\d\d):00Z)?\Z", re.ASCII)


def parse(value: str) -> int:
    match = STAMP.fullmatch(value) if isinstance(value, str) else None
    if not match:
        raise ValueError(f"expected YYYY-MM-DD or YYYY-MM-DDTHH:00Z, got {value!r}")
    year, month, day = map(int, match.groups()[:3])
    hour = int(match[4] or 0)
    if not 1800 <= year <= 2199 or hour > 23:
        raise ValueError("input timestamps must be in 1800..2199 with hour 00..23")
    return (date(year, month, day) - EPOCH).days * 24 + hour


def stamp(t: int) -> str:
    day = EPOCH + timedelta(days=t // 24)
    return f"{day.isoformat()}T{t % 24:02d}:00Z"


def index(grain: str, t: int) -> int:
    if grain == "hour":
        return t
    if grain == "day":
        return t // 24
    if grain == "week":
        return (t + 72) // 168  # Monday, 1969-12-29
    if grain == "month":
        day = EPOCH + timedelta(days=t // 24)
        return (day.year - 1970) * 12 + day.month - 1
    raise ValueError(f"unknown grid {grain!r}")


def boundary(grain: str, i: int) -> int:
    if grain == "hour":
        return i
    if grain == "day":
        return i * 24
    if grain == "week":
        return i * 168 - 72
    if grain == "month":
        year, month = divmod(i, 12)
        return (date(1970 + year, month + 1, 1) - EPOCH).days * 24
    raise ValueError(f"unknown grid {grain!r}")


def aligned(grain: str, key: str) -> int:
    t = parse(key)
    i = index(grain, t)
    if boundary(grain, i) != t:
        raise ValueError(f"{key!r} is not a {grain} boundary")
    return i


def overlap(grain: str, start: int, stop: int) -> tuple[int, int]:
    """Return the grid slots intersecting a nonempty integer-hour interval."""
    if stop <= start:
        raise ValueError("empty time interval")
    return index(grain, start), index(grain, stop - 1) + 1
