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
python -m moviequotes.quotes    # which Wikiquote page each favorite maps to, and how many quotes fit
python -m moviequotes.quotes "Heat (1995)"   # one film, with every usable quote listed
python -m moviequotes.ratings   # his top-rated films, from the export and his RSS feed
python -m moviequotes.posters   # fetch and cache posters for the favorites (or "Title (Year)")
python -m unittest -v           # runs the tests (offline; Wikiquote and OMDb are faked)
```

Films are the `favorites` in `config.toml` plus his `top_films` highest-rated films on Letterboxd
(see Ratings below). Quotes come from Wikiquote. Each film's page is found by trying
"Title (Year film)", "Title (film)", "Title", then a search, and only accepted if Wikiquote files
it as a film from that year (±1). Every bulleted quote and Dialogue exchange is kept, minus
[stage directions]; quotes outside 30–220 characters are skipped when picking. Results are cached
per film in `cache/quotes/` for 90 days (30 for films with no page), and an expired cache is still
used if Wikiquote can't be reached.

## Posters

Posters come from [OMDb](https://www.omdbapi.com/). Get a free key at omdbapi.com/apikey.aspx
(1,000 requests a day; click the activation link in the email), then save it on its own in
`data/omdb_api_key.txt` (gitignored; `deploy.ps1` copies it to the Pi) or set `OMDB_API_KEY`.
Check it with `python -m moviequotes.posters`.

Each film is looked up by title and year, falling back to a search that allows the year either
side. Posters are saved to `cache/posters/` the first time a film comes up, and at most
`max_posters` are kept: when the cache is full, the oldest download is deleted to make room.
Films OMDb has no poster for are noted in `cache/posters/missing.json` and asked about again after
30 days. With no key, or while OMDb can't be reached, cards use the full-width layout without a poster.

## Ratings

His ratings come from two places, merged per film (title + year), newest rating wins:

- **`data/ratings.csv`**, from a Letterboxd export (he does Settings → Data → Export your data,
  then unzip and copy `ratings.csv` into `data/`). It has every film he has rated, and is gitignored.
- **His public RSS feed** (`letterboxd.com/<user>/rss/`): his ~50 latest diary entries and reviews
  with their stars, fetched at most once a day. Every rated entry seen is kept in
  `cache/ratings.json`, so ratings logged after the export keep counting once they scroll off the feed.

The app rechecks the film list hourly; if the feed can't be reached, the cached ratings are used and
it tries again an hour later. Films are ranked by stars, ties going to the more recently rated.
A rating changed or removed without a diary entry only shows up in a fresh export. Without an
export, only the ~50 films in the feed are known (low-rated ones included).

## Config

`config.toml` at the repo root:

| Setting | Default | Meaning |
| --- | --- | --- |
| `display` | `"preview"` | `"preview"` = emulator window on Windows; `"inky"` = the real panel on the Pi |
| `interval_minutes` | `5` | Minutes between quotes |
| `flash` | `true` | Preview only: flash black, then white, before each quote, like the e-ink refresh |
| `letterboxd_user` | `""` | Whose ratings pick the films; `""` = favorites only |
| `top_films` | `100` | How many of his highest-rated films to quote |
| `max_posters` | `150` | Posters kept in `cache/posters/`; when full, the oldest is deleted for a new one |
| `favorites` | `[]` | Films always quoted, as `"Title (Year)"`; no favorites and no ratings = cycle the sample quotes |

## Fonts

`assets/fonts/` holds static, Latin-subset cuts of [Literata](https://github.com/googlefonts/literata)
(quote text) and [Oswald](https://github.com/googlefonts/OswaldFont) (title), both under the SIL Open Font
License (see the `OFL-*.txt` files there). They are bundled so text renders identically on Windows and the Pi.

## Setup (Pi)

See [docs/pi-setup.md](docs/pi-setup.md) for the first-time setup: flashing the card, fitting
the display, and installing the app as a service that starts at boot. After that, every change
reaches the frame with one command from Windows:

```powershell
.\scripts\deploy.ps1          # copy the app to the Pi and restart the frame
```

The Pi gets Pimoroni's `inky` library in its own venv; `inky` is never needed on Windows.
