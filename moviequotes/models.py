from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Film:
    title: str
    year: int | None = None
    rating: float | None = None  # Letterboxd stars, 0.5–5.0 in half steps
