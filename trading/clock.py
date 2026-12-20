"""NSE session times in Indian Standard Time."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
SESSION_OPEN = time(9, 15)
SESSION_CLOSE = time(15, 30)
SQUARE_OFF = time(15, 20)
MAX_QUOTE_AGE = timedelta(minutes=45)


def to_ist(moment: datetime) -> datetime:
    return moment.astimezone(IST)


def ist_date(moment: datetime) -> date:
    return to_ist(moment).date()


def at_ist(day: date, clock: time) -> datetime:
    return datetime.combine(day, clock, tzinfo=IST).astimezone(UTC)


def market_open(now: datetime, quote_time: datetime | None) -> bool:
    """True during a weekday session when the latest quote is recent.

    There is no holiday calendar, so a stale quote marks the market as closed.
    """
    local = to_ist(now)
    if local.weekday() >= 5 or not SESSION_OPEN <= local.time() < SESSION_CLOSE:
        return False
    return quote_time is not None and now - quote_time <= MAX_QUOTE_AGE


def before_square_off(now: datetime) -> bool:
    return to_ist(now).time() < SQUARE_OFF
