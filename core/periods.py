from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class Period:
    since: datetime
    until: datetime
    label: str


def start_of_month(moment: datetime) -> datetime:
    return moment.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def previous_month(now: datetime) -> Period:
    until = start_of_month(now)
    since = start_of_month(until - timedelta(days=1))
    return Period(since, until, since.strftime("%B %Y"))


def resolve_period(period: str, now: datetime) -> Period:
    if period == "week":
        return Period(now - timedelta(days=7), now, "Last 7 days")
    if period == "month":
        return Period(start_of_month(now), now, now.strftime("%B %Y"))
    if period == "last_month":
        return previous_month(now)
    raise ValueError(f"Unknown period: {period}")
