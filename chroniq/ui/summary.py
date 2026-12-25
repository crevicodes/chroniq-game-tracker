"""The Summary screen: totals, charts and statistics."""

from datetime import date, timedelta

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from chroniq.stats import Summary, format_time, summarise
from chroniq.ui.state import State
from chroniq.ui.widgets import (
    AppPicture, BarChart, BigNumber, Choice, HourBlocks, Meter, NameLabel, Panel, clear,
    hour_name, label, scrolled,
)  # fmt: skip

KINDS = [("game", "Games"), ("app", "Apps"), ("all", "All")]
PERIODS = [("today", "Today"), ("week", "7 days"), ("all", "All time")]
NOUNS = {"game": "games", "app": "apps", "all": "games and apps"}
COLOURS = {"game": "main", "app": "second", "all": "text"}
TOP_COUNT = 5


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
        self.kind, self.period = "game", "today"

        kinds, periods = Choice(KINDS, self.kind), Choice(PERIODS, self.period)
        kinds.chosen.connect(lambda kind: self._choose(kind=kind))
        periods.chosen.connect(lambda period: self._choose(period=period))
        filters = QHBoxLayout()
        filters.addWidget(kinds)
        filters.addStretch()
        filters.addWidget(periods)

        self.total, self.total_note = BigNumber(), label(look="lead", wrap=True)
        self.total_note.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.chart = BarChart()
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

        self.cards = [StatCard() for _ in range(4)]
        cards = QHBoxLayout()
        cards.setSpacing(16)
        for card in self.cards:
            cards.addWidget(card, 1)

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

        content = QWidget()
        page = QVBoxLayout(content)
        page.setContentsMargins(36, 28, 36, 28)
        page.setSpacing(22)
        page.addLayout(filters)
        page.addWidget(hero)
        page.addLayout(cards)
        page.addLayout(bottom)
        page.addStretch()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scrolled(content))

        state.apps_changed.connect(self.refresh)
        self.refresh()

    def _choose(self, **choice: str) -> None:
        self.kind = choice.get("kind", self.kind)
        self.period = choice.get("period", self.period)
        self.refresh()

    def refresh(self) -> None:
        today = date.today()
        # The chart always shows a week, even when the total is only for today.
        since = None if self.period == "all" else today - timedelta(days=6)
        apps = [
            app
            for app in self.state.database.apps()
            if app.kind != "off" and self.kind in (app.kind, "all")
        ]
        sessions = self.state.database.sessions(since)
        summary = summarise(apps, sessions, self.period, self.state.count_as, today)
        self._show(summary)

    def _show(self, summary: Summary) -> None:
        when = {
            "today": "today",
            "week": "in the last 7 days",
            "all": f"since {summary.since.day} {summary.since:%B %Y}",
        }[self.period]
        what = {"game": "gaming", "app": "apps", "all": "games and apps"}[self.kind]
        colour = COLOURS[self.kind]
        self.total.setText(format_time(summary.total))
        self.total_note.setText(f"of {what} {when}")
        self.chart.show_bars(summary.bars, colour)

        for card, stat in zip(self.cards, self._stats(summary, when)):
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
            text = f"No {NOUNS[self.kind]} recorded {when} yet."
            self.top_rows.addWidget(label(text, "muted", wrap=True), 0, 0, 1, 3)

        self.hours.show_hours(summary.hours, colour)
        busiest = summary.hours.index(max(summary.hours))
        self.hours_note.setText(
            f"Busiest from {hour_name(busiest)} to {hour_name(busiest + 1)}. Each block is 3 hours."
            if summary.total
            else "Each block is 3 hours."
        )

    def _stats(self, summary: Summary, when: str) -> list[tuple[str, str, str]]:
        most = ("Most time", "Nothing yet", "")
        if summary.top:
            app, seconds = summary.top[0]
            most = ("Most time", app.name, format_time(seconds))
        longest = ("Longest session", "0m", "")
        if summary.longest:
            app, seconds = summary.longest
            longest = ("Longest session", format_time(seconds), app.name)
        if self.period == "today":
            change = summary.total - summary.yesterday
            third = (
                "Compared with yesterday",
                f"{format_time(abs(change))} {'less' if change < 0 else 'more'}",
                f"Yesterday was {format_time(summary.yesterday)}",
            )
        else:
            busiest = max(summary.bars, key=lambda bar: bar.seconds)
            unit = "day" if self.period == "week" else "month"
            third = (
                "Daily average",
                format_time(summary.daily_average),
                f"Busiest {unit}: {busiest.label}" if summary.total else "",
            )
        count = (f"Different {NOUNS[self.kind]}", str(len(summary.top)), f"used {when}")
        return [most, longest, third, count]
