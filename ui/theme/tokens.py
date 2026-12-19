"""Color, typography and spacing tokens for the v1.3 theme."""

from dataclasses import dataclass
from pathlib import Path
import sys

from PyQt6.QtGui import QFont, QFontDatabase
from PyQt6.QtWidgets import QApplication

LEATHER_DEEP = "#1C1410"
LEATHER_BASE = "#271C16"
LEATHER_RAISED = "#34251D"
LEATHER_STITCH = "#6E5338"
SEAM_DARK = "#3A2C21"
INSET_EDGE = "#5A4531"
SCROLL_THUMB_DARK = "#6F5739"
SCROLL_THUMB_HOVER = "#967647"
SCROLL_THUMB_LIGHT = "#A88D63"
SCROLL_THUMB_LIGHT_HOVER = "#8B6F46"

BAIZE_BASE = "#182B21"
GUNMETAL_BASE = "#242220"
GUNMETAL_WELL = "#191715"
GUNMETAL_RIM = "#7E633A"
WALNUT_BASE = "#2A1C13"

PARCHMENT_BASE = "#F1E7D3"
PARCHMENT_HEADER = "#E6D7BA"
PARCHMENT_ALT_ROW = "#E9DEC6"
PARCHMENT_INPUT = "#F8F2E4"
PARCHMENT_DIVIDER = "#B89E72"
PARCHMENT_CONTROL_EDGE = "#82623D"

BRASS_DARK = "#6A4F2B"
BRASS_MID = "#9A7844"
BRASS_BRIGHT = "#C8A668"
FOCUS_ON_DARK = "#E5C784"
FOCUS_ON_LIGHT = "#4A2F18"

INK_ON_DARK = "#F4ECDC"
INK_MUTED_DARK = "#BFB19A"
INK_ON_PARCHMENT = "#221D17"
INK_MUTED_PARCHMENT = "#5F5343"
DISABLED_DARK_FG = "#D4C5AD"
DISABLED_DARK_BG = "#45382D"
DISABLED_LIGHT_FG = "#6E6050"
DISABLED_LIGHT_BG = "#E9DEC6"
ERROR_FG = "#7A2426"
ERROR_BG = "#F7D6CE"
ICON_EMERALD_ON_DARK = "#57B783"
ICON_CRIMSON_ON_DARK = "#ED8E86"

PANEL_PADDING = 12
CONTROL_GAP = 8


@dataclass(frozen=True)
class EnamelRamp:
    default: tuple[str, str]
    hover: tuple[str, str]
    pressed: tuple[str, str]
    foreground: str
    rim: str


ENAMEL_RAMPS = {
    "primary": EnamelRamp(("#1E5B3A", "#123C25"), ("#236B44", "#16492D"),
                          ("#17492E", "#0E311E"), INK_ON_DARK, BRASS_BRIGHT),
    "destructive": EnamelRamp(("#7A2426", "#4E1416"), ("#8C2B2D", "#5E191B"),
                              ("#651D1F", "#401011"), INK_ON_DARK, BRASS_MID),
    "accent": EnamelRamp(("#C79F60", "#AE8448"), ("#D1AA6E", "#B88E51"),
                         ("#C29A5D", "#AD8247"), INK_ON_PARCHMENT, BRASS_DARK),
    "secondary": EnamelRamp(("#3C3128", "#28201A"), ("#4A3C31", "#322820"),
                            ("#312820", "#211A15"), INK_ON_DARK, BRASS_MID),
}
AMBER_OVERRIDE = EnamelRamp(("#C8933F", "#B78332"), ("#D19D49", "#C18D3A"),
                            ("#BA8735", "#A8772B"), INK_ON_PARCHMENT, BRASS_DARK)
AMBER_LABEL_FILL = AMBER_OVERRIDE.default[0]
TIMELINE_CLIP_FILLS = {"Image": "#394F68", "Audio": "#315954", "Battle": "#773D39"}
TIMELINE_HIDDEN_FILL = "#4A433C"
TIMELINE_PLAYHEAD = BRASS_BRIGHT
BADGE_COLORS = {
    "authored": (INK_ON_PARCHMENT, PARCHMENT_HEADER),
    "encounter": (INK_ON_DARK, ENAMEL_RAMPS["secondary"].hover[0]),
    "session": (INK_ON_PARCHMENT, AMBER_OVERRIDE.default[0]),
    "dm_only": (INK_ON_DARK, ENAMEL_RAMPS["destructive"].default[0]),
    "warning": (INK_ON_PARCHMENT, AMBER_OVERRIDE.default[1]),
    "error": (ERROR_FG, ERROR_BG),
    "success": (INK_ON_DARK, ENAMEL_RAMPS["primary"].default[0]),
}


DISPLAY_FONT_FAMILY = "IM FELL English SC"
UI_FONT_FAMILY = "Spectral"
_FONT_LOADED_APP_ID = None


def resource_dir() -> Path:
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = Path(meipass) / "resources"
        if candidate.is_dir():
            return candidate
    return Path(__file__).resolve().parents[2] / "resources"


def _reset_bundled_fonts(*_args) -> None:
    global _FONT_LOADED_APP_ID
    _FONT_LOADED_APP_ID = None


def ensure_bundled_fonts() -> None:
    """Register bundled SIL-OFL D&D typography once per QApplication instance."""
    global _FONT_LOADED_APP_ID
    app = QApplication.instance()
    if app is None:
        return
    app_id = id(app)
    families = QFontDatabase.families()
    if (
        _FONT_LOADED_APP_ID == app_id
        and DISPLAY_FONT_FAMILY in families
        and UI_FONT_FAMILY in families
    ):
        return
    fonts_dir = resource_dir() / "fonts"
    if fonts_dir.is_dir():
        for font_path in sorted(fonts_dir.glob("*.ttf")):
            try:
                QFontDatabase.addApplicationFontFromData(font_path.read_bytes())
            except OSError:
                continue
    if _FONT_LOADED_APP_ID != app_id:
        app.destroyed.connect(_reset_bundled_fonts)
    _FONT_LOADED_APP_ID = app_id


def display_font(size_pt=14, bold=False):
    """Engraved display font (IM FELL English SC) for brass headers, plaques, and titles."""
    ensure_bundled_fonts()
    families = QFontDatabase.families()
    if DISPLAY_FONT_FAMILY in families:
        family = DISPLAY_FONT_FAMILY
    elif "Georgia" in families:
        family = "Georgia"
    else:
        family = "serif"
    font = QFont(family)
    font.setStyleHint(QFont.StyleHint.Serif)
    font.setPointSizeF(size_pt)
    if bold:
        font.setWeight(QFont.Weight.DemiBold)
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.9)
    return font


def heading_font(size_pt=14, bold=True):
    ensure_bundled_fonts()
    families = QFontDatabase.families()
    if UI_FONT_FAMILY in families:
        family = UI_FONT_FAMILY
    elif "Georgia" in families:
        family = "Georgia"
    else:
        family = "serif"
    font = QFont(family)
    font.setStyleHint(QFont.StyleHint.Serif)
    font.setPointSizeF(size_pt)
    font.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    return font


def ui_font(size_pt=13, tabular=False):
    ensure_bundled_fonts()
    if UI_FONT_FAMILY in QFontDatabase.families():
        font = QFont(UI_FONT_FAMILY)
        font.setStyleHint(QFont.StyleHint.Serif)
    else:
        font = QApplication.font()
    font.setPointSizeF(size_pt)
    if tabular:
        font.setFeature(QFont.Tag(b"tnum"), 1)
    return font


def mono_font(size_pt=11):
    font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    font.setPointSizeF(size_pt)
    return font


def _linear_channel(value):
    channel = value / 255
    return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4


def relative_luminance(hex_color):
    rgb = hex_color.removeprefix("#")
    if len(rgb) != 6:
        raise ValueError(f"Expected a six-digit RGB color, got {hex_color!r}")
    red, green, blue = (_linear_channel(int(rgb[i:i + 2], 16)) for i in (0, 2, 4))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast_ratio(fg_hex, bg_hex):
    dark, light = sorted((relative_luminance(fg_hex), relative_luminance(bg_hex)))
    return (light + 0.05) / (dark + 0.05)
