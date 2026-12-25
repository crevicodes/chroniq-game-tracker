"""Works out the numbers on the Summary screen.

Several apps are usually open at once, so adding up how long each was open
would count the same minute many times. The total is instead the time in which
at least one of them was open. Time in front never overlaps.
"""

from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from chroniq.database import SavedApp, SavedSession

PERIODS = ("today", "week", "all")
HOUR_BLOCK = 3  # the "Time of day" chart has one block per 3 hours
MOST_MONTHS = 12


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


@dataclass(frozen=True)
class Summary:
    total: float
    since: date
    bars: list[Bar]
    top: list[tuple[SavedApp, float]]  # most time first
    longest: tuple[SavedApp, float] | None
    hours: list[float]  # seconds in each 3-hour block of the day
    yesterday: float
    daily_average: float


def summarise(
    apps: list[SavedApp],
    sessions: list[SavedSession],
    period: str,
    count_as: str,
    today: date,
) -> Summary:
    """Summarise `sessions` for `apps`. `count_as` is the default way to count."""
    by_id = {app.id: app for app in apps}
    front_only = {app.id for app in apps if (app.count_as or count_as) == "front"}
    sessions = [session for session in sessions if session.app_id in by_id]

    def seconds(session: SavedSession) -> float:
        return session.front_seconds if session.app_id in front_only else session.open_seconds

    by_day: Counter[date] = Counter()
    pieces = _pieces(sessions, front_only)
    first = min((piece.start.date() for piece in pieces), default=today)
    since = {"today": today, "week": today - timedelta(days=6), "all": first}[period]

    hours = [0.0] * (24 // HOUR_BLOCK)
    for piece in pieces:
        for start, end in _split_into_blocks(piece.start, piece.end):
            amount = (end - start).total_seconds() * piece.rate
            by_day[start.date()] += amount
            if start.date() >= since:
                hours[start.hour // HOUR_BLOCK] += amount

    total = sum(amount for day, amount in by_day.items() if day >= since)

    per_app: Counter[int] = Counter()
    for session in sessions:
        if session.started_at.date() >= since:
            per_app[session.app_id] += seconds(session)
    # Under a second is noise from a window that flashed up.
    top = [(by_id[app_id], amount) for app_id, amount in per_app.most_common() if amount >= 1]

    longest = None
    recent = [session for session in sessions if session.started_at.date() >= since]
    for app_id, amount in _whole_sessions(recent, seconds):
        if amount >= 1 and (longest is None or amount > longest[1]):
            longest = (by_id[app_id], amount)

    return Summary(
        total=total,
        since=since,
        bars=_month_bars(by_day, first, today) if period == "all" else _day_bars(by_day, today, period),
        top=top,
        longest=longest,
        hours=hours,
        yesterday=by_day[today - timedelta(days=1)],
        daily_average=total / ((today - since).days + 1),
    )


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


def _split_into_blocks(start: datetime, end: datetime):
    """Cut a stretch of time wherever a 3-hour block or a day ends."""
    while start < end:
        block = datetime.combine(start.date(), time(start.hour // HOUR_BLOCK * HOUR_BLOCK))
        block_end = min(end, block + timedelta(hours=HOUR_BLOCK))
        yield start, block_end
        start = block_end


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


def _day_bars(by_day: Counter, today: date, period: str) -> list[Bar]:
    days = [today - timedelta(days=ago) for ago in range(6, -1, -1)]
    return [
        Bar(
            "Today" if day == today else day.strftime("%a"),
            by_day[day],
            period == "week" or day == today,
        )
        for day in days
    ]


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
