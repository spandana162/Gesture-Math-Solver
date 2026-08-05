"""Colour themes for the desktop interface.

Themes are plain data. Every widget reads its colours from the active
:class:`Theme`, so switching themes at runtime is a matter of re-reading these
values and repainting -- no restart required.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True)
class Theme:
    """A complete colour palette for the application.

    Attributes:
        name: Machine-readable identifier.
        display_name: Name shown in the UI.
        bg: Window background.
        surface: Panel/card background.
        surface_alt: Slightly raised surface, for rows and inputs.
        border: Hairline borders.
        text: Primary text colour.
        text_dim: Secondary text colour.
        text_dimmer: Tertiary/disabled text colour.
        accent: Primary brand colour.
        accent_alt: Secondary accent, used for gradients and highlights.
        success: Positive state (good FPS, connected camera).
        warning: Cautionary state.
        error: Error state.
        overlay_bg: BGR tuple for OpenCV overlay panels.
        overlay_text: BGR tuple for OpenCV overlay text.
        overlay_accent: BGR tuple for OpenCV accent elements.
        cursor: BGR tuple for the glowing fingertip cursor.
    """

    name: str
    display_name: str
    bg: str
    surface: str
    surface_alt: str
    border: str
    text: str
    text_dim: str
    text_dimmer: str
    accent: str
    accent_alt: str
    success: str
    warning: str
    error: str
    overlay_bg: tuple[int, int, int]
    overlay_text: tuple[int, int, int]
    overlay_accent: tuple[int, int, int]
    cursor: tuple[int, int, int]


#: Default dark theme -- calm, low-contrast, easy on the eyes.
DARK = Theme(
    name="dark",
    display_name="Dark",
    bg="#0d1117",
    surface="#161b22",
    surface_alt="#1c2333",
    border="#2a3140",
    text="#e6edf3",
    text_dim="#9aa5b1",
    text_dimmer="#5c6773",
    accent="#58a6ff",
    accent_alt="#7c3aed",
    success="#3fb950",
    warning="#d29922",
    error="#f85149",
    overlay_bg=(23, 27, 34),
    overlay_text=(243, 237, 230),
    overlay_accent=(255, 166, 88),
    cursor=(255, 166, 88),
)

#: Light theme -- for bright rooms and printed screenshots.
LIGHT = Theme(
    name="light",
    display_name="Light",
    bg="#f4f6fa",
    surface="#ffffff",
    surface_alt="#eef1f6",
    border="#d8dee9",
    text="#111827",
    text_dim="#4b5563",
    text_dimmer="#9ca3af",
    accent="#2563eb",
    accent_alt="#7c3aed",
    success="#059669",
    warning="#d97706",
    error="#dc2626",
    overlay_bg=(250, 250, 250),
    overlay_text=(30, 30, 30),
    overlay_accent=(235, 99, 37),
    cursor=(235, 99, 37),
)

#: Cyberpunk theme -- high-contrast neon, best for demo screenshots.
CYBERPUNK = Theme(
    name="cyberpunk",
    display_name="Cyberpunk",
    bg="#05010f",
    surface="#0d0524",
    surface_alt="#160a33",
    border="#2d1b69",
    text="#f0f0ff",
    text_dim="#a78bfa",
    text_dimmer="#6d28d9",
    accent="#00fff2",
    accent_alt="#ff2bd6",
    success="#00ff9f",
    warning="#ffe600",
    error="#ff2b6d",
    overlay_bg=(36, 5, 13),
    overlay_text=(255, 240, 240),
    overlay_accent=(242, 255, 0),
    cursor=(214, 43, 255),
)

#: Every selectable theme, keyed by name.
THEMES: Final[dict[str, Theme]] = {
    DARK.name: DARK,
    LIGHT.name: LIGHT,
    CYBERPUNK.name: CYBERPUNK,
}

#: Order themes appear in the switcher.
THEME_ORDER: Final[tuple[str, ...]] = (DARK.name, LIGHT.name, CYBERPUNK.name)


def get_theme(name: str) -> Theme:
    """Look up a theme by name.

    Args:
        name: Theme identifier, e.g. ``"cyberpunk"``.

    Returns:
        The matching theme, or :data:`DARK` if the name is unknown.
    """
    return THEMES.get(name, DARK)


def next_theme(current: str) -> str:
    """Return the name of the next theme in the cycle.

    Args:
        current: The currently active theme name.

    Returns:
        The next theme's name, wrapping around at the end.
    """
    try:
        index = THEME_ORDER.index(current)
    except ValueError:
        return THEME_ORDER[0]
    return THEME_ORDER[(index + 1) % len(THEME_ORDER)]
