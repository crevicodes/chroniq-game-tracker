# ChronIQ

Tracks how long you spend in games and other apps on Windows.
Everything is stored on your own PC.

## Install

Download `ChronIQ-Setup-<version>.exe` from the
[latest release](https://github.com/crevicodes/chroniq-game-tracker/releases/latest)
and run it, then open ChronIQ from the Start menu. It
doesn't need Python or an administrator. Windows may warn you that it doesn't
recognise the app, because it isn't signed: choose **More info**, then **Run
anyway**.

To update, quit ChronIQ and run the newer installer. Uninstalling keeps your
recorded time in `%LOCALAPPDATA%\Chroniq`. Delete that folder to remove it too.

## Run from the code

You need Windows and [Python 3.11 or newer](https://www.python.org/downloads/).
In this folder, run:

```
python -m venv .venv
.venv\Scripts\python -m pip install -e .
```

Then open `.venv\Scripts\chroniq.exe`. Pin it to your taskbar to find it again.

## Use

- **Summary** shows your totals, charts and statistics for a day, 7 days or all
  time. Use the arrows to move between days, or click the date to pick one from
  the calendar. You can also click a day in the chart.
- **Games and apps** is where you sort, rename and customise each app, or stop
  recording it.
- **Achievements** shows how complete each of your Steam games is, and every
  achievement in it. Choose your Steam account there to link it.
- **Palettes** changes every colour, the logo included. You can make your own.
- **Settings** covers how time is counted and starting with Windows.

Closing the window keeps recording. ChronIQ stays next to the clock on your
taskbar, where you can right-click it to pause or quit.

## How time is counted

Two numbers are always recorded, so you can switch between them at any time:

- **Open** (the default): the app has a window, even if it's minimised. Apps
  that only sit in the system tray don't count.
- **In front**: you're using the app. This stops after 5 minutes without
  keyboard, mouse or Xbox controller input. Other controllers count only if
  Windows sees them as Xbox controllers.

Time while the PC is asleep never counts. When several apps are open at once,
the big total counts each minute once.

## How games are recognised

Anything in a folder where Steam, Epic, Riot, GOG, Ubisoft, EA, Battle.net or
the Xbox app installed a game counts as that game. For games from anywhere
else, choose Game in Games and apps. It also moves the time you've already spent.

## Where achievements come from

ChronIQ reads the files Steam already keeps on your PC, so it doesn't need your
password and sends nothing anywhere. Steam adds a game's achievements to those
files once you've installed or played it on this PC, and updates them while
Steam is running.

Only Steam is supported. Epic has no official way for other apps to read your
achievements.

## Commands

These work without the window:

| Command | What it does |
| --- | --- |
| `python -m chroniq run` | Tracks until you press Ctrl+C |
| `python -m chroniq report` | Shows today's time per app (or add `week` or `all`) |
| `python -m chroniq report --games` | Shows only games (or use `--apps`) |
| `python -m chroniq report --front` | Counts only time in front |
| `python -m chroniq mark "Minecraft" game` | Changes what an app counts as (or use `app`, `off` or `auto`) |

## Where things are

Your data is in `%LOCALAPPDATA%\Chroniq`: `chroniq.db`, your `pictures`, and
`chroniq.log` if something went wrong.

| File | Job |
| --- | --- |
| `chroniq/windows.py` | Asks Windows what's open and in front |
| `chroniq/games.py` | Works out which programs are games |
| `chroniq/steam.py` | Reads your achievements from Steam's files |
| `chroniq/tracker.py` | Adds up the time |
| `chroniq/recorder.py` | Runs the tracker behind the window |
| `chroniq/database.py` | Saves everything |
| `chroniq/stats.py` | Works out the numbers on the Summary screen |
| `chroniq/palettes.py` | The palettes |
| `chroniq/ui/` | The window: one file per screen, plus `calendar.py` for the day picker, `widgets.py` for the retro parts and `pixels.py` for the logo and icons |

To run the tests, install with `pip install -e .[dev]` and run `python -m pytest`.

To make the installer, install with `pip install -e .[build]` and
[Inno Setup 6](https://jrsoftware.org/isdl.php), then run
`python packaging/build.py`. GitHub also builds and tests it for every pull
request.

To release a new version, raise `version` in `pyproject.toml` on `main`. Then open
**Actions**, choose **Installer** and press **Run workflow**.

## Licence

ChronIQ is free to use, change and share under the [MIT licence](LICENSE).
The fonts are [Jersey 15](https://github.com/scfried/soft-type-jersey) and
[IBM Plex Sans](https://github.com/IBM/plex), under the Open Font License.
