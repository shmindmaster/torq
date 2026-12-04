"""Small numeric and time helpers shared by the analytics modules (standard library only)."""
import datetime as dt


def percentile(values, pct):
    """Linear interpolation between closest ranks (the same definition as numpy's default). None for an empty list."""
    xs = sorted(float(v) for v in values)
    if not xs:
        return None
    pos = (len(xs) - 1) * pct / 100.0
    lo = int(pos)
    hi = min(lo + 1, len(xs) - 1)
    return round(xs[lo] + (xs[hi] - xs[lo]) * (pos - lo), 6)


def median(values):
    return percentile(values, 50)


def parse_ts(s):
    """ISO timestamp to an aware datetime (naive input is read as UTC); None when missing or unreadable."""
    if not s:
        return None
    try:
        t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def hours_between(a, b):
    ta, tb = parse_ts(a), parse_ts(b)
    return None if ta is None or tb is None else round((tb - ta).total_seconds() / 3600.0, 6)


def human_hours(h):
    """'45 min', '3.5 h', '2.2 d': a duration given in hours, in the unit a person would say."""
    if h is None:
        return "n/a"
    sec = h * 3600.0
    if sec < 60:
        return f"{round(sec)} s"
    if sec < 3600:
        return f"{round(sec / 60)} min"
    if h < 48:
        return f"{round(h, 1):g} h"
    return f"{round(h / 24, 1):g} d"
