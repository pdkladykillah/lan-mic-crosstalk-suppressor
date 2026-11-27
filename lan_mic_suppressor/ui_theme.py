"""Colours of the dark theme.

Text colours are checked against both surfaces (PANEL and WINDOW) for a
contrast of at least 4.5:1; `tools/ui_shots.py` prints the ratios.
"""

WINDOW = "#16181c"
PANEL = "#23262d"
TRACK = "#101216"
TOOLTIP = "#0d0f12"

TEXT = "#d7dae0"
TEXT_DIM = "#9aa2b0"
TEXT_DISABLED = "#5a606b"  # disabled controls are exempt from the contrast floor
GREEN_TEXT = "#4cc27d"
ORANGE_TEXT = "#f0803c"
RED_TEXT = "#f07070"
YELLOW = "#e0b341"

# Fills. White 24 px bold text sits on the badge colours (3:1 is enough at that
# size); 15 px bold text sits on START, which therefore has to be darker.
GREEN = "#2e9d5b"
ORANGE = "#d9642b"
GRAY = "#5c6370"
GRAY_HOVER = "#4b515c"
STOPPED = "#3a3f4b"
START = "#237a47"
START_HOVER = "#1c6239"
BLUE = "#4c8dd6"  # remote meter bar

ACCENT = "#1f6aa5"
ACCENT_HOVER = "#144870"
ACCENT_LIGHT = "#3b8ed0"  # a focused menu or checkbox
FOCUS = "#9cc7ff"  # focus ring and focused slider knob

SLIDER_TRACK = "#4a4d50"
SLIDER_FILL = "#aab0b5"
DISABLED_FILL = "#33373f"
DISABLED_KNOB = "#4a505c"
TICK = "#3a3f4b"

MONO = "Consolas"  # numeric read-outs only
