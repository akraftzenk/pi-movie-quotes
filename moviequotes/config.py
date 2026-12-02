"""Settings from config.toml at the repo root. Missing file or keys fall back to defaults."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, fields
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.toml"
DISPLAYS = ("preview", "inky")


@dataclass(frozen=True)
class Config:
    display: str = "preview"       # "preview" on Windows, "inky" on the Pi
    interval_minutes: float = 5.0  # time between quotes
    flash: bool = True             # preview only: mimic the e-ink refresh flash

    def __post_init__(self) -> None:
        if self.display not in DISPLAYS:
            raise ValueError(f"display must be one of {DISPLAYS}, not {self.display!r}")
        if isinstance(self.interval_minutes, bool) or not isinstance(self.interval_minutes, (int, float)):
            raise ValueError("interval_minutes must be a number")
        if self.interval_minutes <= 0:
            raise ValueError("interval_minutes must be greater than 0")
        if not isinstance(self.flash, bool):
            raise ValueError("flash must be true or false")


def load_config(path: Path = CONFIG_PATH) -> Config:
    if not path.exists():
        return Config()
    with path.open("rb") as f:
        data = tomllib.load(f)
    unknown = set(data) - {field.name for field in fields(Config)}
    if unknown:
        raise ValueError(f"unknown setting(s) in {path.name}: {', '.join(sorted(unknown))}")
    return Config(**data)
