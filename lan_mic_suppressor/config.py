"""Application settings: defaults, validation, JSON load/save."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, fields
from pathlib import Path

APP_DIR_NAME = "lan-mic-crosstalk-suppressor"

SUPPRESSION_MODES = ("mute", "duck")
SHARED_KEY_MAX_LENGTH = 128
LANGUAGE_SETTINGS = ("auto", "vi", "en")


@dataclass
class AppConfig:
    # --- audio ---
    input_device: str | None = None  # device name; None = system default
    output_device: str | None = None  # None = auto-pick "CABLE Input"
    sample_rate: int = 48000
    block_size: int = 480  # 10 ms at 48 kHz

    # --- interface ---
    language: str = "auto"  # "auto" follows Windows' display language
    check_updates: bool = True
    start_menu_shortcut: bool = True  # .exe only: Start menu entry, found by Windows Search
    start_with_windows: bool = False  # .exe only: start hidden in the tray and start the engine
    shortcut_exe: str = ""  # the .exe the Start menu shortcut was last written for

    # --- network ---
    peer_ip: str = ""
    peer_name: str = ""  # name the peer announced, to follow it if its address changes
    discovery_enabled: bool = True
    local_port: int = 50505
    peer_port: int = 50505
    send_rate_hz: float = 100.0
    peer_timeout_s: float = 0.2
    shared_key: str = ""  # same text on both PCs signs the level packets; empty = unsigned

    # --- differential gate (spec section 4) ---
    bleed_offset_db: float = 18.0
    safety_margin_db: float = 4.0
    remote_threshold_db: float = -35.0
    local_gate_enabled: bool = True
    local_threshold_db: float = -45.0
    suppression_mode: str = "mute"
    duck_gain_db: float = -30.0
    calibrated: bool = False  # set once Auto Calibrate Bleed has succeeded
    calibration_dismissed: bool = False  # the user skipped the first-run calibration
    auto_tune: bool = True  # learn Bleed Offset and both thresholds while running

    # --- experimental: cancel the neighbour with the other PC's raw audio ---
    reference_cancel: bool = False  # off unless ticked; both PCs must tick it
    reference_delay_ms: float = 50.0  # starting microphone delay; corrected while running

    # --- envelope ---
    attack_ms: float = 3.0
    hold_ms: float = 150.0
    release_ms: float = 50.0
    local_hold_ms: float = 200.0
    lookahead_ms: float = 10.0

    def validated(self) -> "AppConfig":
        """Return a copy with every field coerced to its type and clamped."""
        values = {}
        for f in fields(self):
            value = getattr(self, f.name)
            default = getattr(_DEFAULTS, f.name)
            values[f.name] = _coerce(f.name, value, default)
        return AppConfig(**values)


# (min, max) for numeric fields. Slider ranges follow spec section 6.4.
_RANGES: dict[str, tuple[float, float]] = {
    "sample_rate": (8000, 192000),
    "block_size": (64, 4096),
    "local_port": (1, 65535),
    "peer_port": (1, 65535),
    "send_rate_hz": (10.0, 200.0),
    "peer_timeout_s": (0.05, 5.0),
    "bleed_offset_db": (0.0, 50.0),
    "safety_margin_db": (-10.0, 15.0),
    "remote_threshold_db": (-60.0, 0.0),
    "local_threshold_db": (-80.0, 0.0),
    "duck_gain_db": (-60.0, -6.0),
    "attack_ms": (0.0, 50.0),
    "hold_ms": (0.0, 1000.0),
    "release_ms": (0.0, 500.0),
    "local_hold_ms": (0.0, 1000.0),
    "lookahead_ms": (0.0, 30.0),
    "reference_delay_ms": (20.0, 150.0),
}

_DEFAULTS = AppConfig()


def _coerce(name: str, value, default):
    if name in ("input_device", "output_device"):
        return value if isinstance(value, str) and value else None
    if name == "suppression_mode":
        return value if value in SUPPRESSION_MODES else default
    if name == "language":
        return value if value in LANGUAGE_SETTINGS else default
    if name == "peer_name":
        return value.strip()[:64] if isinstance(value, str) else default
    if name == "shared_key":
        return value.strip()[:SHARED_KEY_MAX_LENGTH] if isinstance(value, str) else default
    if isinstance(default, bool):
        return value if isinstance(value, bool) else default
    if isinstance(default, str):
        return value if isinstance(value, str) else default
    # numeric: reject bool (a subclass of int), NaN and non-numbers
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        return default
    lo, hi = _RANGES[name]
    value = min(max(value, lo), hi)
    return int(round(value)) if isinstance(default, int) else float(value)


def default_config_path() -> Path:
    if sys.platform == "win32" and os.environ.get("APPDATA"):
        base = Path(os.environ["APPDATA"])
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / APP_DIR_NAME / "config.json"


def load_config(path: Path | None = None) -> AppConfig:
    """Load settings. A missing or corrupt file yields defaults, never an error."""
    path = path or default_config_path()
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return AppConfig()
    if not isinstance(raw, dict):
        return AppConfig()
    known = {f.name for f in fields(AppConfig)}
    return AppConfig(**{k: v for k, v in raw.items() if k in known}).validated()


def save_config(cfg: AppConfig, path: Path | None = None) -> Path:
    """Write settings atomically (temp file + rename)."""
    path = Path(path or default_config_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(asdict(cfg.validated()), indent=2), encoding="utf-8")
    os.replace(tmp, path)
    return path
