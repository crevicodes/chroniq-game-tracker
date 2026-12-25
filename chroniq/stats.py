"""Works out the numbers on the Summary screen.

Several apps are usually open at once, so adding up how long each was open
would count the same minute many times. The total is instead the time in which
at least one of them was open. Time in front never overlaps.
"""

from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from chroniq.database import SavedApp, SavedSession

PERIODS = ("day", "week", "all")
HOUR_BLOCK = 3  # the "Time of day" chart has one block per 3 hours
MOST_MONTHS = 12
BARS_AFTER = 3  # days the chart shows after the chosen day, once they've happened


@dataclass(frozen=True)
class Piece:
    """A stretch of time. `rate` is the part of it that counts, from 0 to 1."""

    start: datetime
    end: datetime
    rate: float


@dataclass(frozen=True)
class Bar:
    label: str
    seconds: float
    highlighted: bool
    day: date | None = None  # None when the bar is a month


@dataclass(frozen=True)
class Streak:
    """Days in a row with something recorded."""

    current: int
    longest: int


@dataclass(frozen=True)
class Summary:
    total: float
    since: date
    until: date
    bars: list[Bar]
    top: list[tuple[SavedApp, float]]  # most time first
    longest: tuple[SavedApp, float] | None
    hours: list[float]  # seconds in each 3-hour block of the day
    before: float  # the total of the day or 7 days before
    daily_average: float
    session_count: int
    average_session: float
    open_total: float  # time with something open, however you count time
    front_total: float
    days_used: int
    first_start: datetime | None
    last_end: datetime | None
    timeline: list[tuple[SavedApp, list[tuple[datetime, datetime]]]]  # same order as `top`
    week_hours: list[tuple[str, list[float]]]  # each weekday's seconds in every hour


def summarise(
    apps: list[SavedApp],
    sessions: list[SavedSession],
    period: str,
    count_as: str,
    today: date,
    day: date | None = None,
) -> Summary:
    """Summarise `sessions` for `apps`. `count_as` is the default way to count.

    `day` is the day to show, or the last of the 7 days. It starts out as today.
    `sessions` needs to cover at least the days that `days_needed` returns.
    """
    day = day or today
    by_id = {app.id: app for app in apps}
    front_only = {app.id for app in apps if (app.count_as or count_as) == "front"}
    sessions = [session for session in sessions if session.app_id in by_id]

    def seconds(session: SavedSession) -> float:
        return session.front_seconds if session.app_id in front_only else session.open_seconds

    pieces = _pieces(sessions, front_only)
    first = min((piece.start.date() for piece in pieces), default=today)
    until = today if period == "all" else day
    since = {"day": day, "week": day - timedelta(days=6), "all": first}[period]

    by_hour = _by_hour(pieces)
    by_day = Counter({one: sum(hours) for one, hours in by_hour.items()})
    shown = {one: hours for one, hours in by_hour.items() if since <= one <= until}
    hours = [0.0] * (24 // HOUR_BLOCK)
    for amounts in shown.values():
        for hour, amount in enumerate(amounts):
            hours[hour // HOUR_BLOCK] += amount
    total = sum(hours)
    length = (until - since).days + 1
    before = sum(by_day[since - timedelta(days=ago)] for ago in range(1, length + 1))

    recent = [session for session in sessions if since <= session.started_at.date() <= until]
    per_app: Counter[int] = Counter()
    for session in recent:
        per_app[session.app_id] += seconds(session)
    # Under a second is noise from a window that flashed up.
    top = [(by_id[app_id], amount) for app_id, amount in per_app.most_common() if amount >= 1]

    whole = [(app_id, amount) for app_id, amount in _whole_sessions(recent, seconds) if amount >= 1]
    longest = None
    if whole:
        app_id, amount = max(whole, key=lambda session: session[1])
        longest = (by_id[app_id], amount)

    stretches = defaultdict(list)
    for session in recent:
        if session.ended_at > session.started_at:
            stretches[session.app_id].append((session.started_at, session.ended_at))
    top_ids = {app.id for app, _ in top}
    counted = [session for session in recent if session.app_id in top_ids]

    return Summary(
        total=total,
        since=since,
        until=until,
        bars=(
            _month_bars(by_day, first, today)
            if period == "all"
            else _day_bars(by_day, today, day, period)
        ),
        top=top,
        longest=longest,
        hours=hours,
        before=before,
        daily_average=total / length,
        session_count=len(whole),
        average_session=sum(amount for _, amount in whole) / len(whole) if whole else 0,
        open_total=sum(
            (piece.end - piece.start).total_seconds() for piece in _pieces(recent, set())
        ),
        front_total=sum(session.front_seconds for session in recent),
        days_used=sum(sum(amounts) >= 1 for amounts in shown.values()),
        first_start=min((session.started_at for session in counted), default=None),
        last_end=max((session.ended_at for session in counted), default=None),
        timeline=[(app, stretches[app.id]) for app, _ in top],
        week_hours=_week_hours(shown, since, period),
    )


def days_needed(period: str, day: date) -> tuple[date | None, date | None]:
    """The first and last day whose sessions `summarise` needs. None means no limit."""
    if period == "all":
        return None, None
    # 13 days back covers the 7 days shown and the 7 to compare them with.
    return day - timedelta(days=13), day + timedelta(days=BARS_AFTER)


def time_by_day(
    apps: list[SavedApp], sessions: list[SavedSession], count_as: str
) -> dict[date, float]:
    """The total for each day, counted the same way as in `summarise`."""
    ids = {app.id for app in apps}
    front_only = {app.id for app in apps if (app.count_as or count_as) == "front"}
    pieces = _pieces([session for session in sessions if session.app_id in ids], front_only)
    return {day: sum(hours) for day, hours in _by_hour(pieces).items()}


def streak(used: set[date], until: date, today: date) -> Streak:
    """The days in a row that end on `until`, and the most there have ever been."""
    # Today isn't over yet, so it can't have broken the streak.
    day = until - timedelta(days=1) if until == today and until not in used else until
    current = 0
    while day in used:
        current += 1
        day -= timedelta(days=1)
    longest = run = 0
    previous = None
    for day in sorted(used):
        run = run + 1 if previous == day - timedelta(days=1) else 1
        longest = max(longest, run)
        previous = day
    return Streak(current, longest)


def _by_hour(pieces: list[Piece]) -> dict[date, list[float]]:
    """The seconds that count in each of a day's 24 hours, for every day with any."""
    days: dict[date, list[float]] = {}
    for piece in pieces:
        for start, end in _split_into_hours(piece.start, piece.end):
            hours = days.setdefault(start.date(), [0.0] * 24)
            hours[start.hour] += (end - start).total_seconds() * piece.rate
    return days


def _week_hours(
    shown: dict[date, list[float]], since: date, period: str
) -> list[tuple[str, list[float]]]:
    """One row per weekday: in date order for 7 days, Monday first for all time."""
    first = since - timedelta(days=since.weekday()) if period == "all" else since
    rows = []
    for ahead in range(7):
        weekday = first + timedelta(days=ahead)
        hours = [0.0] * 24
        for day, amounts in shown.items():
            if day.weekday() == weekday.weekday():
                hours = [a + b for a, b in zip(hours, amounts)]
        rows.append((weekday.strftime("%a"), hours))
    return rows


def _pieces(sessions: list[SavedSession], front_only: set[int]) -> list[Piece]:
    """Turn sessions into stretches of time that don't overlap."""
    # Join the open times: 1-3 pm and 2-4 pm become 1-4 pm.
    joined: list[list[datetime]] = []
    for session in sorted(sessions, key=lambda session: session.started_at):
        if session.app_id in front_only or session.ended_at <= session.started_at:
            continue
        if joined and session.started_at <= joined[-1][1]:
            joined[-1][1] = max(joined[-1][1], session.ended_at)
        else:
            joined.append([session.started_at, session.ended_at])
    pieces = [Piece(start, end, 1) for start, end in joined]

    # Then add time in front, but only where nothing above was already counted.
    # We know how much of a session was in front, not when, so spread it evenly.
    starts = [start for start, _ in joined]
    for session in sessions:
        length = (session.ended_at - session.started_at).total_seconds()
        if session.app_id not in front_only or length <= 0:
            continue
        rate = min(1, session.front_seconds / length)
        position = session.started_at
        index = max(0, bisect_right(starts, position) - 1)
        while index < len(joined) and joined[index][0] < session.ended_at:
            start, end = joined[index]
            if start > position:
                pieces.append(Piece(position, start, rate))
            position = max(position, end)
            index += 1
        if position < session.ended_at:
            pieces.append(Piece(position, session.ended_at, rate))
    return pieces


def _split_into_hours(start: datetime, end: datetime):
    """Cut a stretch of time wherever an hour ends."""
    while start < end:
        hour = start.replace(minute=0, second=0, microsecond=0)
        hour_end = min(end, hour + timedelta(hours=1))
        yield start, hour_end
        start = hour_end


def _whole_sessions(sessions: list[SavedSession], seconds) -> list[tuple[int, float]]:
    """Session lengths, with the two halves of a midnight session put together."""
    by_app = defaultdict(list)
    for session in sessions:
        by_app[session.app_id].append(session)
    lengths = []
    for app_id, group in by_app.items():
        previous_end = None
        for session in sorted(group, key=lambda session: session.started_at):
            passes_midnight = (
                previous_end is not None
                and previous_end.date() != session.started_at.date()
                and (session.started_at - previous_end).total_seconds() <= 5
            )
            if passes_midnight:
                lengths[-1] = (app_id, lengths[-1][1] + seconds(session))
            else:
                lengths.append((app_id, seconds(session)))
            previous_end = session.ended_at
    return lengths


def _day_bars(by_day: Counter, today: date, chosen: date, period: str) -> list[Bar]:
    # A single day sits in the middle of its chart, so you see both sides of it.
    after = 0 if period == "week" else BARS_AFTER
    last = min(today, chosen + timedelta(days=after))

    def name(day: date) -> str:
        if day == today:
            return "Today"
        # Weekdays alone are clear only for the last 7 days.
        return day.strftime("%a") if last == today else f"{day:%a} {day.day}"

    days = [last - timedelta(days=ago) for ago in range(6, -1, -1)]
    return [Bar(name(day), by_day[day], period == "week" or day == chosen, day) for day in days]


def _month_bars(by_day: Counter, first: date, today: date) -> list[Bar]:
    by_month: Counter[tuple[int, int]] = Counter()
    for day, amount in by_day.items():
        by_month[day.year, day.month] += amount
    bars = []
    year, month = today.year, today.month
    while (year, month) >= (first.year, first.month) and len(bars) < MOST_MONTHS:
        bars.insert(0, Bar(date(year, month, 1).strftime("%b"), by_month[year, month], True))
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    return bars


def format_time(seconds: float) -> str:
    """Like "2h 05m", for people rather than stopwatches."""
    minutes = int(seconds / 60 + 0.5)
    if minutes < 1:
        return "0m" if seconds < 1 else "<1m"
    if minutes < 60:
        return f"{minutes}m"
    return f"{minutes // 60}h {minutes % 60:02}m"
