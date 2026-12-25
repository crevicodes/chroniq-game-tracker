"""The logo and icons, drawn as text: each X is one pixel.

They hold no colours, so every palette can draw them in its own.
"""

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QPainter

from chroniq.palettes import Palette

Cells = list[tuple[int, int]]

LETTER_C = """
..XXXXX..
.XXXXXXX.
XXX...XXX
XX.......
XX.......
XX.......
XX.......
XX.......
XXX...XXX
.XXXXXXX.
..XXXXX..
"""
LETTER_H = """
XX.....
XX.....
XX.....
XXXXXX.
XXXXXXX
XXX..XX
XX...XX
XX...XX
XX...XX
"""
LETTER_R = """
XXXXX.
XXXXXX
XXX.XX
XX....
XX....
XX....
XX....
"""
LETTER_O = """
.XXXXX.
XXXXXXX
XX...XX
XX...XX
XX...XX
XXXXXXX
.XXXXX.
"""
LETTER_N = """
XXXXXX.
XXXXXXX
XXX..XX
XX...XX
XX...XX
XX...XX
XX...XX
"""
LETTER_I = """
XXXX
XXXX
.XX.
.XX.
.XX.
.XX.
.XX.
.XX.
.XX.
XXXX
XXXX
"""
Q_RING = """
....XXXXXX....
..XXXXXXXXXX..
.XXXX....XXXX.
.XXX......XXX.
XXX........XXX
XX..........XX
XX..........XX
XX..........XX
XX..........XX
XXX........XXX
.XXX......XXX.
.XXXX....XXXX.
..XXXXXXXXXX..
....XXXXXX....
"""
Q_HANDS = """
..............
..............
..............
..............
......X.......
......X.......
......X.......
......XX......
........X.....
"""
Q_TAIL = "\n" * 10 + """
..........XX....
..........XXX...
...........XXX..
............XXX.
.............XXX
..............XX
""".strip("\n")
SPARKLE = """
.X.
XXX
.X.
"""
TILE = """
..XXXXXXXXXXXXXXXXXXXX..
.XXXXXXXXXXXXXXXXXXXXXX.
""" + "XXXXXXXXXXXXXXXXXXXXXXXX\n" * 20 + """
.XXXXXXXXXXXXXXXXXXXXXX.
..XXXXXXXXXXXXXXXXXXXX..
""".strip("\n")
SPIKES = """
........................
...........XX...........
...........XX...........
..........XXXX..........
........................
........................
........................
........................
........................
........................
...X................X...
.XXX................XXX.
.XXX................XXX.
...X................X...
........................
........................
........................
........................
........................
........................
..........XXXX..........
...........XX...........
...........XX...........
"""

# Pictures you can give an app. All pictures and menu icons are 8 by 8.
PICTURES = {
    "controller": """
........
.XXXXXX.
X.XXXX.X
...XX...
X.XXXX.X
XXXXXXXX
XX....XX
........
""",
    "sword": """
......XX
.....XXX
....XXX.
X..XXX..
XXXXX...
.XXX....
XXXX....
XX.XX...
""",
    "heart": """
........
.XX..XX.
XXXXXXXX
XXXXXXXX
XXXXXXXX
.XXXXXX.
..XXXX..
...XX...
""",
    "star": """
...XX...
...XX...
XXXXXXXX
.XXXXXX.
..XXXX..
.XXXXXX.
.XX..XX.
XX....XX
""",
    "ghost": """
..XXXX..
.XXXXXX.
X..XX..X
X..XX..X
XXXXXXXX
XXXXXXXX
XXXXXXXX
X.XX.XX.
""",
    "skull": """
.XXXXXX.
XXXXXXXX
X..XX..X
X..XX..X
XXXXXXXX
.XX..XX.
.XXXXXX.
.X.XX.X.
""",
    "chat": """
XXXXXXXX
XXXXXXXX
X.X.X.XX
XXXXXXXX
XXXXXXXX
.XX.....
.X......
........
""",
}
MENU = {
    "summary": """
......XX
......XX
...XX.XX
...XX.XX
XX.XX.XX
XX.XX.XX
XX.XX.XX
XX.XX.XX
""",
    "apps": """
XXX..XXX
XXX..XXX
XXX..XXX
........
........
XXX..XXX
XXX..XXX
XXX..XXX
""",
    "achievements": """
XXXXXXXX
X.XXXX.X
X.XXXX.X
.XXXXXX.
..XXXX..
...XX...
...XX...
.XXXXXX.
""",
    "palettes": """
...XX...
...XX...
..XXXX..
.XXXXXX.
XXXXXXXX
XX.XXXXX
.X..XXX.
..XXXX..
""",
    "settings": """
...XX...
.XXXXXX.
.XX..XX.
XX....XX
XX....XX
.XX..XX.
.XXXXXX.
...XX...
""",
}


def cells(art: str, left: int = 0, top: int = 0) -> Cells:
    """The position of every X."""
    rows = art.removeprefix("\n").split("\n")
    return [
        (left + x, top + y) for y, row in enumerate(rows) for x, mark in enumerate(row) if mark == "X"
    ]


ARROW = cells("""
........
........
XX....XX
XXX..XXX
.XXXXXX.
..XXXX..
...XX...
........
""")


ARROW_LEFT = """
....XX..
...XXX..
..XXX...
.XXX....
.XXX....
..XXX...
...XXX..
....XX..
"""
ARROW_RIGHT = """
..XX....
..XXX...
...XXX..
....XXX.
....XXX.
...XXX..
..XXX...
..XX....
"""


def _line(left: int, top: int, length: int) -> Cells:
    return [(left + x, top) for x in range(length)]


LOGO_SIZE = (72, 20)
LOGO_TEXT = (
    cells(LETTER_C, 4, 3)
    + cells(LETTER_H, 14, 4)
    + cells(LETTER_R, 22, 6)
    + cells(LETTER_O, 29, 6)
    + cells(LETTER_N, 37, 6)
)
LOGO_MAIN = (
    cells(LETTER_I, 46, 2)
    + cells(Q_RING, 51, 1)
    + cells(Q_HANDS, 51, 1)
    + _line(13, 15, 39)
    + cells(SPARKLE, 1, 0)
    + cells(SPARKLE, 0, 6)
    + cells(SPARKLE, 1, 15)
    + cells(SPARKLE, 67, 0)
    + [(70, 7), (9, 18)]
)
LOGO_SHADE = cells(Q_TAIL, 51, 1) + _line(48, 15, 4)

ICON_SIZE = (24, 24)
ICON_TILE = cells(TILE)
ICON_MAIN = cells(Q_RING, 5, 5)
ICON_SHADE = cells(SPIKES) + cells(Q_TAIL, 5, 5)
ICON_TEXT = cells(Q_HANDS, 5, 5)


def draw(painter: QPainter, area: QRectF, size: tuple[int, int], pixels: Cells, colour: str) -> None:
    """Draw pixels from a grid of `size`, scaled to fill `area`."""
    width, height = area.width() / size[0], area.height() / size[1]
    fill = QColor(colour)
    for x, y in pixels:
        # Round each edge, not each size, so neighbours always touch.
        left, right = round(area.x() + x * width), round(area.x() + (x + 1) * width)
        top, bottom = round(area.y() + y * height), round(area.y() + (y + 1) * height)
        painter.fillRect(left, top, right - left, bottom - top, fill)


def draw_logo(painter: QPainter, area: QRectF, palette: Palette) -> None:
    draw(painter, area, LOGO_SIZE, LOGO_TEXT, palette.text)
    draw(painter, area, LOGO_SIZE, LOGO_MAIN, palette.main)
    draw(painter, area, LOGO_SIZE, LOGO_SHADE, palette.shade)


def draw_icon(painter: QPainter, area: QRectF, palette: Palette, tile: str) -> None:
    draw(painter, area, ICON_SIZE, ICON_TILE, tile)
    draw(painter, area, ICON_SIZE, ICON_MAIN, palette.main)
    draw(painter, area, ICON_SIZE, ICON_SHADE, palette.shade)
    draw(painter, area, ICON_SIZE, ICON_TEXT, palette.text)
