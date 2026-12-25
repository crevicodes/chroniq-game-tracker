# Chroniq

Tracks how long you spend in games and other apps on Windows.
Everything is stored on your own PC.

This is an early version: a background tracker and a text report. A proper
window comes next.

## Set up

You need Windows and [Python 3.11 or newer](https://www.python.org/downloads/).
In this folder, run:

```
python -m venv .venv
.venv\Scripts\activate
pip install -e .[dev]
```

## Use

| Command | What it does |
| --- | --- |
| `python -m chroniq run` | Tracks until you press Ctrl+C |
| `python -m chroniq report` | Shows today's time per app |
| `python -m chroniq report week` | Shows the last 7 days (or use `all`) |
| `python -m chroniq report --front` | Counts only time in front |
| `python -m chroniq report --games` | Shows only games (or use `--apps`) |
| `python -m chroniq mark "Minecraft" game` | Corrects a missed game (or use `app` or `auto`) |

To check your totals while it tracks, use a second terminal.

## How time is counted

Chroniq always records two numbers, so you can switch between them at any time:

- **Open** (the default): the app has a window, even if it's minimised. Apps
  that only sit in the system tray don't count.
- **In front**: you're using the app. This stops after 5 minutes without
  keyboard, mouse or Xbox controller input. Other controllers count only if
  Windows sees them as Xbox controllers.

Time while the PC is asleep never counts.

## How games are recognised

Anything in a folder where Steam, Epic, Riot, GOG, Ubisoft, EA, Battle.net or
the Xbox app installed a game counts as that game. For games from anywhere
else, use `mark`. It also moves the time you've already spent.

## Where things are

Your data is in `%LOCALAPPDATA%\Chroniq\chroniq.db`.

| File | Job |
| --- | --- |
| `chroniq/windows.py` | Asks Windows what's open and in front |
| `chroniq/games.py` | Works out which programs are games |
| `chroniq/tracker.py` | Adds up the time |
| `chroniq/database.py` | Saves it and works out totals |
| `chroniq/__main__.py` | The commands above |

Run the tests with `python -m pytest`.
