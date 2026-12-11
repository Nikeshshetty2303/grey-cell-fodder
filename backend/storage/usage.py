from datetime import UTC, datetime, timedelta

from .db import database


def _us_daylight_time(moment: datetime) -> bool:
    """US daylight time: second Sunday of March 02:00 to first Sunday of November 02:00."""
    march = datetime(moment.year, 3, 8, 10, tzinfo=UTC)  # 02:00 PST
    start = march + timedelta(days=(6 - march.weekday()) % 7)
    november = datetime(moment.year, 11, 1, 9, tzinfo=UTC)  # 02:00 PDT
    end = november + timedelta(days=(6 - november.weekday()) % 7)
    return start <= moment < end


def pacific_day(moment: datetime) -> tuple[datetime, datetime]:
    """The Pacific calendar day around a UTC moment, as UTC bounds. YouTube's quota day.

    Computed by hand because Windows has no time zone database without an extra package.
    """
    offset = timedelta(hours=-7 if _us_daylight_time(moment) else -8)
    local_midnight = (moment + offset).replace(hour=0, minute=0, second=0, microsecond=0)
    start = local_midnight - offset
    return start, start + timedelta(days=1)


def log_api_usage(service: str, units: int) -> None:
    with database() as db, db:
        db.execute(
            "INSERT INTO api_usage (at, service, units) VALUES (?, ?, ?)",
            (datetime.now(UTC).isoformat(), service, units),
        )


def units_since(service: str, since: datetime) -> int:
    with database() as db:
        row = db.execute(
            "SELECT COALESCE(SUM(units), 0) FROM api_usage WHERE service = ? AND at >= ?",
            (service, since.isoformat()),
        ).fetchone()
    return int(row[0])
