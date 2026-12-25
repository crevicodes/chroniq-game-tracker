"""The picture shown next to each app.

An app's `picture` is empty (use the program's own icon), "pixel:<name>" (one
from pixels.PICTURES) or "file:<name>" (an image you chose, copied into
Chroniq's folder so it keeps working if you move the original).
"""

import zlib
from pathlib import Path

from PySide6.QtCore import QFileInfo, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap, QRegion
from PySide6.QtWidgets import QFileIconProvider

from chroniq.database import SavedApp
from chroniq.palettes import DARK_TEXT
from chroniq.ui import pixels, theme

STORED_SIZE = 256
ICON_SIZE = 96
TILE_COLOURS = [
    "#e0a458", "#f2c14e", "#ff8b94", "#cdbb8a", "#8fd6a5", "#a4d17c",
    "#ffab7a", "#a6b1ff", "#9cc8ea", "#c9c3d3", "#d0c6e4", "#b9d4f0",
]  # fmt: skip


class Pictures:
    def __init__(self, folder: Path):
        self.folder = folder
        self._icons: dict[str, QPixmap] = {}

    def draw(self, painter: QPainter, area: QRectF, app: SavedApp) -> None:
        kind, _, name = (app.picture or "").partition(":")
        image = QPixmap(str(self.folder / name)) if kind == "file" else QPixmap()
        if not app.picture:
            image = self._program_icon(app.path)
        if not image.isNull():
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawPixmap(area, image, QRectF(image.rect()))
            return

        # crc32 rather than hash(), which changes each time Python starts.
        colour = TILE_COLOURS[zlib.crc32(app.original_name.encode()) % len(TILE_COLOURS)]
        painter.fillRect(area, QColor(colour))
        if kind == "pixel" and name in pixels.PICTURES:
            inset = area.width() * 0.2
            inner = area.adjusted(inset, inset, -inset, -inset)
            pixels.draw(painter, inner, (8, 8), pixels.cells(pixels.PICTURES[name]), DARK_TEXT)
        else:
            painter.setPen(QColor(DARK_TEXT))
            painter.setFont(theme.pixel_font(round(area.height() * 0.8)))
            painter.drawText(area, Qt.AlignmentFlag.AlignCenter, app.name[:1].upper())

    def add(self, app: SavedApp, file: str) -> str | None:
        """Copy an image into Chroniq's folder. None if it isn't an image."""
        image = QImage(file)
        if image.isNull():
            return None
        side = min(image.width(), image.height())
        square = image.copy((image.width() - side) // 2, (image.height() - side) // 2, side, side)
        if side > STORED_SIZE:
            square = square.scaledToWidth(
                STORED_SIZE, Qt.TransformationMode.SmoothTransformation
            )
        self.folder.mkdir(parents=True, exist_ok=True)
        name = f"{app.id}.png"
        return f"file:{name}" if square.save(str(self.folder / name)) else None

    def _program_icon(self, path: str) -> QPixmap:
        if path not in self._icons:
            icon = QPixmap()
            if path.lower().endswith(".exe") and Path(path).is_file():
                full = QFileIconProvider().icon(QFileInfo(path)).pixmap(256, 256)
                icon = trim_icon(full)
            self._icons[path] = icon
        return self._icons[path]


def trim_icon(icon: QPixmap) -> QPixmap:
    """Windows puts small icons in the corner of a big empty image. Cut them out."""
    if icon.isNull():
        return icon
    icon = QPixmap(icon)
    icon.setDevicePixelRatio(1)
    used = QRegion(icon.mask()).boundingRect() if icon.hasAlphaChannel() else icon.rect()
    side = max(used.width(), used.height())
    if 0 < side <= icon.width() / 2:
        left = used.center().x() - (side - 1) // 2
        top = used.center().y() - (side - 1) // 2
        icon = icon.copy(QRect(left, top, side, side))
    if icon.width() > ICON_SIZE:
        icon = icon.scaledToWidth(ICON_SIZE, Qt.TransformationMode.SmoothTransformation)
    return icon
