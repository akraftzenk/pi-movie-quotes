"""Main loop: every N minutes pick a film, get a quote, render it, show it.

    python -m moviequotes

Until the Wikiquote and Letterboxd sources exist, it cycles through the sample quotes.
"""

from __future__ import annotations

from .config import load_config
from .display import make_display
from .samples import sample_cards


def main() -> None:
    config = load_config()
    display = make_display(config)
    cards = sample_cards()
    try:
        display.run(lambda: next(cards), config.interval_minutes * 60)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
