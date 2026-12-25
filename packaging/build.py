"""Makes the installer: `python packaging/build.py`, on Windows.

Needs `pip install -e .[build]` and Inno Setup 6 (https://jrsoftware.org/isdl.php).
The installer ends up in the dist folder.
"""

import os
import subprocess
import tomllib
from pathlib import Path

import PyInstaller.__main__
from PIL import Image
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QImage, QPainter

from chroniq import palettes
from chroniq.ui import pixels

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
ICON = BUILD / "chroniq.ico"
ICON_SIZES = [16, 24, 32, 48, 64, 256]


def make_icon() -> None:
    """Draw the Q logo in the default palette, in every size Windows asks for."""
    drawing = QImage(960, 960, QImage.Format.Format_RGBA8888)
    drawing.fill(Qt.GlobalColor.transparent)
    painter = QPainter(drawing)
    pixels.draw_icon(painter, QRectF(0, 0, 960, 960), palettes.DEFAULT, palettes.DEFAULT.panel)
    painter.end()
    image = Image.frombytes("RGBA", (960, 960), bytes(drawing.constBits()))
    images = [image.resize((size, size), Image.Resampling.BOX) for size in ICON_SIZES]
    images[-1].save(
        ICON,
        sizes=[(size, size) for size in ICON_SIZES],
        append_images=images[:-1],
        bitmap_format="bmp",
    )


def make_program() -> None:
    fonts = ROOT / "chroniq" / "ui" / "fonts"
    PyInstaller.__main__.run([
        str(ROOT / "packaging" / "start.py"),
        "--name=ChronIQ",
        f"--paths={ROOT}",  # it can't follow `pip install -e` to the code by itself
        "--windowed",
        "--noconfirm",
        f"--icon={ICON}",
        f"--add-data={fonts}{os.pathsep}chroniq/ui/fonts",
        f"--distpath={BUILD / 'program'}",
        f"--workpath={BUILD / 'work'}",
        f"--specpath={BUILD}",
    ])


def make_installer() -> None:
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    inno = Path(os.environ["ProgramFiles(x86)"]) / "Inno Setup 6" / "ISCC.exe"
    script = ROOT / "packaging" / "installer.iss"
    subprocess.run([inno, "/Qp", f"/DVersion={version}", script], check=True)


if __name__ == "__main__":
    BUILD.mkdir(exist_ok=True)
    make_icon()
    make_program()
    make_installer()
