"""The Summary screen: totals, charts and statistics for a day, 7 days or all time."""

from datetime import date, timedelta

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from chroniq.database import SavedApp
from chroniq.stats import (
    Streak, Summary, days_needed, format_time, streak, summarise, time_by_day,
)  # fmt: skip
from chroniq.ui import pixels
from chroniq.ui.calendar import CalendarPopup
from chroniq.ui.state import State
from chroniq.ui.widgets import (
    AppPicture, BarChart, BigNumber, Choice, HourBlocks, Meter, NameLabel, Panel, PixelButton,
    Timeline, WeekGrid, clear, clock_hour, clock_time, hour_name, label, long_day, scrolled,
)  # fmt: skip

KINDS = [("game", "Games"), ("app", "Apps"), ("all", "All")]
PERIODS = [("day", "Day"), ("week", "7 days"), ("all", "All time")]
NOUNS = {"game": "games", "app": "apps", "all": "games and apps"}
COLOURS = {"game": "main", "app": "second", "all": "text"}
TOP_COUNT = 5
TIMELINE_COUNT = 8


def day_range(first: date, last: date) -> str:
    """Like "10 to 16 December", or "28 November to 4 December"."""
    month = "" if first.month == last.month else f" {first:%B}"
    return f"{first.day}{month} to {last.day} {last:%B}"


class StatCard(Panel):
    def __init__(self):
        super().__init__(padding=18, spacing=2)
        self.name, self.value = label(look="muted", wrap=True), label(look="number", wrap=True)
        self.note = label(look="muted", wrap=True)
        for part in (self.name, self.value, self.note):
            self.box.addWidget(part)
        self.box.addStretch()

    def show_stat(self, name: str, value: str, note: str) -> None:
        self.name.setText(name)
        self.value.setText(value)
        self.note.setText(note)


class SummaryScreen(QWidget):
    def __init__(self, state: State):
        super().__init__()
        self.setObjectName("page")
        self.state = state
        self.kind, self.period = "game", "day"
        # The day shown, or the last of the 7 days. None follows today past midnight.
        self.day: date | None = None

        kinds, self.periods = Choice(KINDS, self.kind), Choice(PERIODS, self.period)
        kinds.chosen.connect(lambda kind: self._choose(kind=kind))
        self.periods.chosen.connect(lambda period: self._choose(period=period))
        filters = QHBoxLayout()
        filters.addWidget(kinds)
        filters.addStretch()
        filters.addWidget(self.periods)

        self.total, self.total_note = BigNumber(), label(look="lead", wrap=True)
        self.total_note.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.chart = BarChart()
        self.chart.day_clicked.connect(self.show_day)
        words = QVBoxLayout()
        words.setSpacing(4)
        words.addStretch(1)
        words.addWidget(self.total)
        words.addWidget(self.total_note)
        words.addStretch(1)
        hero_row = QHBoxLayout()
        hero_row.setSpacing(32)
        hero_row.addLayout(words, 1)
        hero_row.addWidget(self.chart, 2)
        hero = Panel(padding=28)
        hero.box.addLayout(hero_row)

        self.cards = [StatCard() for _ in range(8)]
        cards = QGridLayout()
        cards.setSpacing(16)
        for index, card in enumerate(self.cards):
            cards.addWidget(card, index // 4, index % 4)
            cards.setColumnStretch(index % 4, 1)

        self.top_title = label(look="heading")
        self.top_rows = QGridLayout()
        self.top_rows.setHorizontalSpacing(14)
        self.top_rows.setVerticalSpacing(6)
        self.top_rows.setColumnStretch(1, 1)
        top = Panel()
        top.box.addWidget(self.top_title)
        top.box.addLayout(self.top_rows)
        top.box.addStretch()

        self.hours, self.hours_note = HourBlocks(), label(look="muted", wrap=True)
        hours = Panel()
        hours.box.addWidget(label("Time of day", "heading"))
        hours.box.addWidget(self.hours)
        hours.box.addWidget(self.hours_note)
        hours.box.addStretch()

        bottom = QHBoxLayout()
        bottom.setSpacing(16)
        bottom.addWidget(top, 3)
        bottom.addWidget(hours, 2)

        self.when_title, self.when_note = label(look="heading"), label(look="muted", wrap=True)
        self.timeline, self.week_grid = Timeline(), WeekGrid()
        self.when = Panel()
        for part in (self.when_title, self.timeline, self.week_grid, self.when_note):
            self.when.box.addWidget(part)

        content = QWidget()
        page = QVBoxLayout(content)
        page.setContentsMargins(36, 28, 36, 28)
        page.setSpacing(22)
        page.addLayout(filters)
        page.addLayout(self._day_picker())
        page.addWidget(hero)
        page.addLayout(cards)
        page.addLayout(bottom)
        page.addWidget(self.when)
        page.addStretch()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scrolled(content))

        state.apps_changed.connect(self.refresh)
        self.refresh()

    def _day_picker(self) -> QHBoxLayout:
        self.back = PixelButton(picture=pixels.ARROW_LEFT)
        self.forward = PixelButton(picture=pixels.ARROW_RIGHT)
        self.back.clicked.connect(lambda: self._step(-1))
        self.forward.clicked.connect(lambda: self._step(1))
        self.day_button = PixelButton()
        self.day_button.setToolTip("Open the calendar")
        self.day_button.clicked.connect(self._open_calendar)
        self.today_button = PixelButton("Go to today")
        self.today_button.clicked.connect(lambda: self._pick(date.today()))
        self.calendar = CalendarPopup(self, self._times_between)
        self.calendar.picked.connect(self._pick)
        row = QHBoxLayout()
        row.setSpacing(6)
        for button in (self.back, self.day_button, self.forward, self.today_button):
            row.addWidget(button)
        row.addStretch()
        return row

    def _choose(self, **choice: str) -> None:
        self.kind = choice.get("kind", self.kind)
        self.period = choice.get("period", self.period)
        self.refresh()

    def show_day(self, day: date) -> None:
        """Show one day, whichever period was chosen before."""
        self.period = "day"
        self.periods.set_value("day")
        self._pick(day)

    def _pick(self, day: date) -> None:
        if self.period == "all":
            self.period = "day"
            self.periods.set_value("day")
        self.day = None if day >= date.today() else day
        self.refresh()

    def _step(self, direction: int) -> None:
        days = 7 if self.period == "week" else 1
        self._pick((self.day or date.today()) + timedelta(days=direction * days))

    def _open_calendar(self) -> None:
        today = date.today()
        day = self.day or today
        length = {"day": 1, "week": 7, "all": 0}[self.period]
        self.calendar.open_below(
            self.day_button,
            day,
            selected={day - timedelta(days=ago) for ago in range(length)},
            first=self._first_day(),
            last=today,
            colour=COLOURS[self.kind],
        )

    def _first_day(self) -> date:
        today = date.today()
        return min(self.state.database.first_day() or today, today)

    def _apps(self) -> list[SavedApp]:
        return [
            app
            for app in self.state.database.apps()
            if app.kind != "off" and self.kind in (app.kind, "all")
        ]

    def _times_between(self, first: date, last: date) -> dict[date, float]:
        sessions = self.state.database.sessions(first, last)
        return time_by_day(self._apps(), sessions, self.state.count_as)

    def _streak(self, apps: list[SavedApp], until: date, today: date) -> Streak:
        front_only = {a.id: (a.count_as or self.state.count_as) == "front" for a in apps}
        used = {
            day
            for day, app_id, open_, front in self.state.database.daily_totals()
            if app_id in front_only and (front if front_only[app_id] else open_) >= 1
        }
        return streak(used, until, today)

    def refresh(self) -> None:
        today = date.today()
        day = self.day or today
        apps = self._apps()
        sessions = self.state.database.sessions(*days_needed(self.period, day))
        summary = summarise(apps, sessions, self.period, self.state.count_as, today, day)
        self._show_picker(summary, today)
        self._show(summary, self._streak(apps, summary.until, today), today)

    def _show_picker(self, summary: Summary, today: date) -> None:
        since, until = summary.since, summary.until
        first = self._first_day()
        if self.period == "all":
            text = "Pick a day"
        elif self.period == "week":
            text = f"{day_range(since, until)} {until.year}"
        else:
            text = long_day(until)
        self.day_button.setText(text)
        self.day_button.updateGeometry()
        self.back.setEnabled(self.period != "all" and since > first)
        self.forward.setEnabled(self.period != "all" and until < today)
        self.today_button.setVisible(self.period != "all" and until < today)
        unit = "7 days" if self.period == "week" else "day"
        self.back.setAccessibleName(f"Previous {unit}")
        self.forward.setAccessibleName(f"Next {unit}")

    def _when(self, summary: Summary, today: date) -> str:
        since, until = summary.since, summary.until
        if self.period == "all":
            return f"since {since.day} {since:%B %Y}"
        if self.period == "week":
            if until == today:
                return "in the last 7 days"
            return f"from {day_range(since, until)}"
        if until == today:
            return "today"
        if until == today - timedelta(days=1):
            return "yesterday"
        return f"on {until.day} {until:%B}"

    def _show(self, summary: Summary, streak: Streak, today: date) -> None:
        when = self._when(summary, today)
        what = {"game": "gaming", "app": "apps", "all": "games and apps"}[self.kind]
        colour = COLOURS[self.kind]
        self.total.setText(format_time(summary.total))
        self.total_note.setText(f"of {what} {when}")
        self.chart.show_bars(summary.bars, colour)

        for card, stat in zip(self.cards, self._stats(summary, when, streak, today)):
            card.show_stat(*stat)

        self.top_title.setText(f"Top {NOUNS[self.kind]}")
        clear(self.top_rows)
        for row, (app, seconds) in enumerate(summary.top[:TOP_COUNT]):
            meter = Meter(seconds / summary.top[0][1], COLOURS[app.kind])
            self.top_rows.addWidget(AppPicture(self.state.pictures, app, 40), row * 3, 0, 2, 1)
            self.top_rows.addWidget(NameLabel(app.name, "strong"), row * 3, 1)
            time = label(format_time(seconds), "strong")
            self.top_rows.addWidget(time, row * 3, 2, Qt.AlignmentFlag.AlignRight)
            self.top_rows.addWidget(meter, row * 3 + 1, 1, 1, 2)
            self.top_rows.setRowMinimumHeight(row * 3 + 2, 6)
        if not summary.top:
            text = f"No {NOUNS[self.kind]} recorded {when}{' yet' if summary.until == today else ''}."
            self.top_rows.addWidget(label(text, "muted", wrap=True), 0, 0, 1, 3)

        self.hours.show_hours(summary.hours, colour)
        busiest = summary.hours.index(max(summary.hours))
        self.hours_note.setText(
            f"Busiest from {hour_name(busiest)} to {hour_name(busiest + 1)}. Each block is 3 hours."
            if summary.total
            else "Each block is 3 hours."
        )

        self._show_when(summary, colour)

    def _show_when(self, summary: Summary, colour: str) -> None:
        """When things were open: a timeline for a day, a grid of hours for longer."""
        one_day = self.period == "day"
        self.when.setVisible(bool(summary.top))
        self.timeline.setVisible(one_day)
        self.week_grid.setVisible(not one_day)
        if one_day:
            rows = summary.timeline[:TIMELINE_COUNT]
            self.when_title.setText(f"When your {NOUNS[self.kind]} were open")
            self.timeline.show_rows(rows, COLOURS)
            more = len(summary.timeline) - len(rows)
            self.when_note.setText(f"Only the top {len(rows)} are shown." if more else "")
            self.when_note.setVisible(bool(more))
            return
        self.when_title.setText("Your week, hour by hour")
        self.week_grid.show_rows(summary.week_hours, colour)
        _, name, hour = max(
            ((seconds, name, hour) for name, hours in summary.week_hours
             for hour, seconds in enumerate(hours)),
            key=lambda block: block[0],
        )  # fmt: skip
        self.when_note.setText(
            f"Busiest on {name} from {clock_hour(hour)} to {clock_hour(hour + 1)}."
            " A stronger colour means more time."
        )
        self.when_note.setVisible(True)

    def _stats(
        self, summary: Summary, when: str, streak: Streak, today: date
    ) -> list[tuple[str, str, str]]:
        most = ("Most time", "Nothing yet", "")
        if summary.top:
            app, seconds = summary.top[0]
            most = ("Most time", app.name, format_time(seconds))
        longest = ("Longest session", "0m", "")
        if summary.longest:
            app, seconds = summary.longest
            longest = ("Longest session", format_time(seconds), app.name)
        count = (f"Different {NOUNS[self.kind]}", str(len(summary.top)), f"used {when}")
        sessions = (
            "Sessions",
            str(summary.session_count),
            f"{format_time(summary.average_session)} on average" if summary.session_count else "",
        )
        share = summary.front_total / summary.open_total if summary.open_total else 0
        front = (
            "Time in front",
            format_time(summary.front_total),
            f"{min(share, 1):.0%} of the {format_time(summary.open_total)} open" if share else "",
        )
        in_a_row = f"{streak.current} {'day' if streak.current == 1 else 'days'}"
        streaks = ("Days in a row", in_a_row, f"Your longest is {streak.longest}")

        change = summary.total - summary.before
        difference = f"{format_time(abs(change))} {'less' if change < 0 else 'more'}"
        if self.period == "day":
            before = "yesterday" if summary.until == today else "the day before"
            third = (
                f"Compared with {before}",
                difference,
                f"{before.capitalize()} was {format_time(summary.before)}",
            )
            started = ("First opened", "Nothing yet", "")
            if summary.first_start and summary.last_end:
                started = (
                    "First opened",
                    clock_time(summary.first_start),
                    f"Last open at {clock_time(summary.last_end)}",
                )
            return [most, longest, third, count, sessions, front, started, streaks]

        busiest = max(summary.bars, key=lambda bar: bar.seconds)
        unit = "day" if self.period == "week" else "month"
        third = (
            "Daily average",
            format_time(summary.daily_average),
            f"Busiest {unit}: {busiest.label}" if summary.total else "",
        )
        days = (summary.until - summary.since).days + 1
        used = ("Days used", f"{summary.days_used} of {days}", f"{in_a_row} in a row")
        if self.period == "all":
            used = (*used[:2], f"{summary.days_used / days:.0%} of days")
            return [most, longest, third, count, sessions, front, used, streaks]
        compared = (
            "Compared with the 7 days before",
            difference,
            f"They added up to {format_time(summary.before)}",
        )
        return [most, longest, third, count, compared, sessions, front, used]
