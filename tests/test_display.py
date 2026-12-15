import subprocess
import sys
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path

from PIL import Image

from moviequotes.config import Config, load_config
from moviequotes.display import make_display
from moviequotes.models import Film
from moviequotes.palette import PANEL_COLORS
from moviequotes.renderer import HEIGHT, WIDTH

REPO = Path(__file__).resolve().parent.parent


class ConfigTests(unittest.TestCase):
    def _load(self, text: str) -> Config:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            path.write_text(text, encoding="utf-8")
            return load_config(path)

    def test_missing_file_uses_defaults(self):
        self.assertEqual(load_config(Path("does-not-exist.toml")), Config())

    def test_reads_settings(self):
        config = self._load('display = "inky"\ninterval_minutes = 2.5\nflash = false\n')
        self.assertEqual(config, Config(display="inky", interval_minutes=2.5, flash=False))

    def test_rejects_unknown_display(self):
        with self.assertRaises(ValueError):
            self._load('display = "tv"\n')

    def test_rejects_unknown_key(self):
        with self.assertRaises(ValueError):
            self._load('dispaly = "inky"\n')

    def test_reads_favorites(self):
        config = self._load('favorites = ["Heat (1995)", "Dr. Strangelove or: How I Learned (1964)", "Her"]\n')
        self.assertEqual(config.favorites, (
            Film("Heat", 1995), Film("Dr. Strangelove or: How I Learned", 1964), Film("Her"),
        ))

    def test_reads_letterboxd_settings(self):
        config = self._load('letterboxd_user = "kraftmac24"\ntop_films = 50\n')
        self.assertEqual((config.letterboxd_user, config.top_films), ("kraftmac24", 50))

    def test_rejects_bad_letterboxd_settings(self):
        for text in ('letterboxd_user = "letterboxd.com/kraftmac24"\n', "letterboxd_user = 24\n",
                     "top_films = 0\n", "top_films = 2.5\n", "top_films = true\n"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self._load(text)

    def test_reads_max_posters(self):
        self.assertEqual(self._load("max_posters = 20\n").max_posters, 20)
        for value in ("0", "2.5", "true", '"20"'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self._load(f"max_posters = {value}\n")

    def test_rejects_bad_favorites(self):
        for text in ('favorites = "Heat (1995)"\n', 'favorites = [1995]\n', 'favorites = [""]\n'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self._load(text)

    def test_repo_config_loads(self):
        load_config(REPO / "config.toml")

    def test_rejects_bad_interval(self):
        for value in ("0", "-1", "true", '"5"'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self._load(f"interval_minutes = {value}\n")

    def test_repo_config_loads(self):
        load_config()


class BackendIsolationTests(unittest.TestCase):
    def test_app_imports_neither_tkinter_nor_inky(self):
        # tkinter is missing on Raspberry Pi OS Lite and inky is missing on Windows,
        # so neither may be imported until its backend is picked.
        code = ("import sys, moviequotes.app; "
                "bad = {'tkinter', 'inky'} & set(sys.modules); "
                "sys.exit(f'imported {bad}' if bad else 0)")
        result = subprocess.run([sys.executable, "-c", code], cwd=REPO,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    @unittest.skipIf(sys.platform != "win32", "inky may be installed on the Pi")
    def test_inky_without_library_explains(self):
        with self.assertRaisesRegex(RuntimeError, "preview"):
            make_display(Config(display="inky"))


class PreviewDisplayTests(unittest.TestCase):
    def setUp(self):
        from moviequotes.preview_display import PreviewDisplay
        try:
            self.display = PreviewDisplay(flash_ms=150)
        except tk.TclError as e:
            self.skipTest(f"no display available: {e}")
        self.root = self.display._root
        self.canvas = self.display._canvas
        self.root.update()  # map the window first; that can take longer than a flash step

    def tearDown(self):
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def _pump(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.root.update()
            time.sleep(0.005)

    def _cover(self) -> tuple[str, str]:
        cover = self.display._cover
        return self.canvas.itemcget(cover, "state"), self.canvas.itemcget(cover, "fill")

    def test_flash_black_white_then_frame(self):
        frame = Image.new("RGB", (WIDTH, HEIGHT), (255, 0, 0))
        self.display.show(frame)
        self.assertEqual(self._cover(), ("normal", "#000000"))
        self._pump(0.225)
        self.assertEqual(self._cover(), ("normal", "#a1a4a5"))  # panel white
        self._pump(0.15)
        self.assertEqual(self._cover()[0], "hidden")
        self.assertEqual(self.display._photo.width(), WIDTH)
        self.assertEqual(self.display._photo.height(), HEIGHT)

    def test_no_flash(self):
        self.display.flash_ms = 0
        self.display.show(Image.new("RGB", (WIDTH, HEIGHT)))
        self.assertEqual(self._cover()[0], "hidden")
        self.assertIsNotNone(self.display._photo)

    def test_new_frame_cancels_pending_flash(self):
        self.display.show(Image.new("RGB", (WIDTH, HEIGHT), (255, 0, 0)))
        self.display.flash_ms = 0
        self.display.show(Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 255)))
        self._pump(0.35)
        self.assertEqual(self._cover()[0], "hidden")
        self.assertEqual(self.display._photo._PhotoImage__photo.get(0, 0), PANEL_COLORS[4])

    def test_panel_colors_by_default_and_toggle(self):
        self.display.flash_ms = 0
        self.display.show(Image.new("RGB", (WIDTH, HEIGHT), (255, 255, 255)))
        pixel = lambda: self.display._photo._PhotoImage__photo.get(0, 0)
        self.assertEqual(pixel(), PANEL_COLORS[1])
        self.display.toggle_colors()
        self.assertEqual(pixel(), (255, 255, 255))
        self.display.toggle_colors()
        self.assertEqual(pixel(), PANEL_COLORS[1])

    def test_rejects_wrong_size(self):
        with self.assertRaises(ValueError):
            self.display.show(Image.new("RGB", (400, 240)))

    def test_run_advances_on_timer_and_space(self):
        calls = []

        def next_image():
            calls.append(time.monotonic())
            if len(calls) == 2:
                self.root.event_generate("<space>")  # third frame comes from Space
            if len(calls) == 3:
                self.root.after(10, self.display.close)
            return Image.new("RGB", (WIDTH, HEIGHT))

        self.display.flash_ms = 0
        self.root.after(5000, self.display.close)  # safety net
        self.display.run(next_image, interval_s=0.05)
        self.assertEqual(len(calls), 3)


if __name__ == "__main__":
    unittest.main()
