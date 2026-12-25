"""The colour palettes, and the extra shades worked out from each one.

A palette is six colours. Everything on screen, the logo included, is drawn
from them, so changing one changes it everywhere.
"""

from dataclasses import asdict, dataclass

DARK_TEXT, LIGHT_TEXT = "#14121c", "#ffffff"


@dataclass(frozen=True)
class Palette:
    id: str
    name: str
    background: str
    panel: str
    text: str  # also "Chron" in the logo
    main: str  # also "IQ" in the logo, and games in charts
    shade: str
    second: str  # apps in charts

    @property
    def on_main(self) -> str:
        """Text that can be read on top of the main colour."""
        return max(DARK_TEXT, LIGHT_TEXT, key=lambda colour: contrast(colour, self.main))

    @property
    def raised(self) -> str:
        return mix(self.text, self.panel, 0.08)

    @property
    def line(self) -> str:
        return mix(self.text, self.panel, 0.24)

    @property
    def muted(self) -> str:
        return mix(self.text, self.panel, 0.74)

    @property
    def is_light(self) -> bool:
        return brightness(self.background) > 0.3

    @property
    def is_readable(self) -> bool:
        """4.5 is the usual minimum contrast for comfortable reading."""
        return min(contrast(self.text, self.background), contrast(self.text, self.panel)) >= 4.5

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


BUILT_IN = [
    Palette("gold", "Arcade Gold", "#090912", "#161524", "#fce5c4", "#fda632", "#e5741a", "#7cc7ff"),
    Palette("grape", "Grape Soda", "#120b1f", "#211538", "#f2e9ff", "#b98cff", "#8a5cf0", "#6fe0c0"),
    Palette("sea", "Water Level", "#071722", "#0f2736", "#e2f4fa", "#4fc8e8", "#2a92c4", "#ffb86b"),
    Palette("hand", "Handheld", "#10180f", "#1c2a1a", "#e0f0c8", "#9ccc3c", "#6a9c30", "#f0c05a"),
    Palette("cherry", "Extra Life", "#180b10", "#2a141c", "#ffe6e2", "#ff7a86", "#d64a62", "#ffc46b"),
    Palette("paper", "Game Manual", "#f4ead6", "#fff8ea", "#2c2033", "#b8480f", "#7f2f08", "#2460a8"),
    Palette("snow", "Snow Level", "#e4eef5", "#ffffff", "#17263a", "#1f5fbf", "#143f86", "#a83f78"),
]
DEFAULT = BUILT_IN[0]


def _parts(colour: str) -> list[int]:
    return [int(colour[i : i + 2], 16) for i in (1, 3, 5)]


def mix(first: str, second: str, amount: float) -> str:
    """Blend two colours. An `amount` of 1 is all `first`, 0 is all `second`."""
    blended = (
        round(a * amount + b * (1 - amount)) for a, b in zip(_parts(first), _parts(second))
    )
    return "#" + "".join(f"{part:02x}" for part in blended)


def brightness(colour: str) -> float:
    """How bright a colour looks, from 0 to 1 (WCAG relative luminance)."""
    red, green, blue = (
        value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
        for value in (part / 255 for part in _parts(colour))
    )
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(first: str, second: str) -> float:
    """From 1 (identical) to 21 (black on white)."""
    dark, light = sorted((brightness(first), brightness(second)))
    return (light + 0.05) / (dark + 0.05)
