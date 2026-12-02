# pi-movie-quotes

A framed 7.3" color e-ink display (Pimoroni Inky Impression, 800×480, Spectra 6) on a Raspberry Pi
that shows a new quote every few minutes from one of my brother's 100 highest-rated films on Letterboxd.
Quotes come from Wikiquote.

The app is built and tested on Windows in an emulator window, then moved to the Pi by changing one
config setting (`display = "preview"` → `display = "inky"`).

## Setup (Windows)

Requires Python 3.11+ (3.13 recommended, to match Raspberry Pi OS).

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Tkinter ships with the python.org installer on Windows; no extra install needed.

## Try it

```powershell
python -m moviequotes           # emulator window (Space: next quote, C: panel/pure colors, Esc: quit)
python -m moviequotes.samples   # renders sample quote cards to output/*.png
python -m unittest -v           # runs the tests
```

Until the Wikiquote and Letterboxd sources are built, the window cycles through the sample quotes.
Sample posters are read from `cache/posters/` (gitignored, so posters stay out of the repo) until
OMDb is hooked up; a card without a poster falls back to the full-width layout.

## Config

`config.toml` at the repo root:

| Setting | Default | Meaning |
| --- | --- | --- |
| `display` | `"preview"` | `"preview"` = emulator window on Windows; `"inky"` = the real panel on the Pi |
| `interval_minutes` | `5` | Minutes between quotes |
| `flash` | `true` | Preview only: flash black, then white, before each quote, like the e-ink refresh |

## Fonts

`assets/fonts/` holds static, Latin-subset cuts of [Literata](https://github.com/googlefonts/literata)
(quote text) and [Oswald](https://github.com/googlefonts/OswaldFont) (title), both under the SIL Open Font
License (see the `OFL-*.txt` files there). They are bundled so text renders identically on Windows and the Pi.

## Setup (Pi)

Install Pimoroni's `inky` library with their `install.sh` (it enables SPI/I2C and creates a venv),
then install `requirements.txt` into that venv. `inky` is never needed on Windows.
