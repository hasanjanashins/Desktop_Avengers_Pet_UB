"""Defaults, validation, and JSON persistence for caller-supplied pet settings."""

from __future__ import annotations

import json
import math
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, TypedDict


def default_config_path() -> str:
    """Get the absolute config directory path."""
    if sys.platform == "darwin":
        base = os.path.join(os.path.expanduser("~"), "Library", "Application Support")
    elif sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        if appdata and os.path.isabs(appdata):
            base = appdata
        else:
            base = os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME")
        if xdg and xdg.startswith("/"):  # use only if absolute
            base = xdg
        else:
            base = os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "poke-deskbuddy", "config.json")


class PetConfig(TypedDict, total=False):
    animation_speed: float
    movement_speed: float
    roaming_enabled: bool
    reduced_motion: bool
    interaction_enabled: bool
    fall_enabled: bool
    fall_change_threshold: int
    fall_window_seconds: float
    fall_lay_seconds: float
    active_border_enabled: bool
    idle_timeout_seconds: float
    active_border_band_cm: float
    pointer_avoid_enabled: bool
    pointer_avoid_radius: float


REQUIRED_KEYS = frozenset({
    "animation_speed",
    "movement_speed",
    "roaming_enabled",
    "reduced_motion",
    "interaction_enabled",
})

OPTIONAL_DEFAULTS: Dict[str, Any] = {
    "fall_enabled": True,
    "fall_change_threshold": 6,
    "fall_window_seconds": 5.0,
    "fall_lay_seconds": 3.5,
    "active_border_enabled": False,
    "idle_timeout_seconds": 60.0,
    "active_border_band_cm": 5.0,
    "pointer_avoid_enabled": True,
    "pointer_avoid_radius": 115.0,
}

OPTIONAL_KEYS = frozenset(OPTIONAL_DEFAULTS.keys())
_OPTIONAL_BOOL_KEYS = frozenset({"fall_enabled", "active_border_enabled", "pointer_avoid_enabled"})
_OPTIONAL_INT_KEYS = frozenset({"fall_change_threshold"})
_OPTIONAL_FLOAT_KEYS = frozenset({
    "fall_window_seconds",
    "fall_lay_seconds",
    "idle_timeout_seconds",
    "active_border_band_cm",
    "pointer_avoid_radius",
})


# BEGIN task A: defaults and validation
def default_config() -> PetConfig:
    """Return a fresh dictionary of default core settings."""
    return {
        "animation_speed": 1.0,
        "movement_speed": 1.0,
        "roaming_enabled": True,
        "reduced_motion": False,
        "interaction_enabled": True,
    }


def full_default_config() -> PetConfig:
    """Return a fresh dictionary containing both core and extended default settings."""
    merged: Dict[str, Any] = dict(default_config())
    merged.update(OPTIONAL_DEFAULTS)
    return merged  # type: ignore[return-value]


def get_config_value(config: Dict[str, Any], key: str) -> Any:
    """Return key from config or fall back to its default value."""
    if key in config:
        return config[key]
    if key in OPTIONAL_DEFAULTS:
        return OPTIONAL_DEFAULTS[key]
    return default_config()[key]  # type: ignore[literal-required]


def validate_config(values: object) -> PetConfig:
    """Return a fresh, normalized configuration or raise ValueError."""
    if not isinstance(values, dict):
        raise ValueError("Input must be a dictionary")

    keys = set(values.keys())
    missing = REQUIRED_KEYS - keys
    extra = keys - (REQUIRED_KEYS | OPTIONAL_KEYS)
    if missing or extra:
        bad_fields = list(missing) + list(extra)
        raise ValueError(f"Invalid keys: {bad_fields!r}")

    def normalize_positive_float(key: str, value: object) -> float:
        if type(value) not in (int, float):
            raise ValueError(f"{key!r} must be int or float, got {type(value).__name__!r}")
        try:
            result = float(value)
        except OverflowError:
            raise ValueError(f"{key!r} is too large to convert")
        if not math.isfinite(result) or result <= 0:
            raise ValueError(f"{key!r} must be a positive finite number")
        return result

    def normalize_positive_int(key: str, value: object) -> int:
        if type(value) is not int:
            raise ValueError(f"{key!r} must be int, got {type(value).__name__!r}")
        if value < 1:
            raise ValueError(f"{key!r} must be an integer >= 1")
        return value

    def normalize_flag(key: str, value: object) -> bool:
        if type(value) is not bool:
            raise ValueError(f"{key!r} must be bool, got {type(value).__name__!r}")
        return value

    normalized: Dict[str, Any] = {
        "animation_speed": normalize_positive_float("animation_speed", values["animation_speed"]),
        "movement_speed": normalize_positive_float("movement_speed", values["movement_speed"]),
        "roaming_enabled": normalize_flag("roaming_enabled", values["roaming_enabled"]),
        "reduced_motion": normalize_flag("reduced_motion", values["reduced_motion"]),
        "interaction_enabled": normalize_flag("interaction_enabled", values["interaction_enabled"]),
    }

    for key in OPTIONAL_DEFAULTS:
        if key not in values:
            continue
        if key in _OPTIONAL_BOOL_KEYS:
            normalized[key] = normalize_flag(key, values[key])
        elif key in _OPTIONAL_INT_KEYS:
            normalized[key] = normalize_positive_int(key, values[key])
        elif key in _OPTIONAL_FLOAT_KEYS:
            normalized[key] = normalize_positive_float(key, values[key])

    return normalized  # type: ignore[return-value]
# END task A: defaults and validation


# BEGIN task B: loading
def load_config(path: str | os.PathLike[str]) -> PetConfig:
    """Load and validate UTF-8 JSON, returning defaults only if the file is missing."""
    def hook(pairs):
        seen = set()
        for key, _ in pairs:
            if key in seen:
                raise ValueError(f"Duplicate key {key!r}")
            seen.add(key)
        return dict(pairs)

    try:
        stream = open(path, mode="r", encoding="utf-8")
    except FileNotFoundError:
        return default_config()
    with stream:
        decoded = json.load(stream, object_pairs_hook=hook)
    return validate_config(decoded)
# END task B: loading


# BEGIN task C: saving
def save_config(path: str | os.PathLike[str], values: object) -> None:
    """Validate settings and atomically replace the destination with UTF-8 JSON."""
    normalized = validate_config(values)
    destination = Path(path)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=destination.parent, delete=False
        ) as stream:
            temp_path = stream.name
            json.dump(normalized, stream, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_path, destination)
    except BaseException:
        if temp_path is not None:
            try:
                os.unlink(temp_path)
            except OSError:
                pass
        raise
# END task C: saving
