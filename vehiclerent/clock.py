"""Dates and times. Everything is Pakistan time."""
from datetime import date, datetime, timedelta, timezone

PAKISTAN = timezone(timedelta(hours=5))
STAMP = "%Y-%m-%d %H:%M"


def now():
    return datetime.now(PAKISTAN).replace(tzinfo=None, second=0, microsecond=0)


def today():
    return now().date()


def stamp(moment):
    """A date and time as saved in the database. Text in this form sorts by time."""
    return moment.strftime(STAMP)


def read(text):
    """The opposite of stamp()."""
    return datetime.strptime(text, STAMP)


def show_date(value):
    if not value:
        return ""
    day = date.fromisoformat(str(value)[:10])
    return f"{day.day} {day:%b %Y}"


def show_time(value):
    """23 Dec 2026, 9:30 am"""
    if not value:
        return ""
    moment = read(value) if isinstance(value, str) else value
    hour = moment.strftime("%I").lstrip("0")
    return f"{show_date(stamp(moment))}, {hour}:{moment:%M} {'am' if moment.hour < 12 else 'pm'}"
