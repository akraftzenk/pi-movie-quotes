import random
import unittest
from unittest import mock

from PIL import Image

from moviequotes.models import Film
from moviequotes.picker import CardPicker, NoQuotes
from moviequotes.quotes import FilmQuotes, QuoteSourceError
from moviequotes.renderer import HEIGHT, WIDTH

A = Film("Film A", 2001)
B = Film("Film B", 2002)
C = Film("Film C", 2003)


def q(n: int, film: Film) -> str:
    return f"This is quote number {n} from {film.title}, long enough to show."


class FakeSource:
    def __init__(self, quotes_by_film):
        self.quotes_by_film = quotes_by_film

    def quotes_for(self, film):
        found = self.quotes_by_film[film]
        if isinstance(found, Exception):
            raise found
        return FilmQuotes(film.title if found else None, found)


def fake_render(quote, film, poster=None):
    return (film, quote)


class PickerTests(unittest.TestCase):
    def picker(self, quotes_by_film, seed=0):
        return CardPicker(list(quotes_by_film), FakeSource(quotes_by_film), rng=random.Random(seed))

    def picks(self, picker, n):
        with mock.patch("moviequotes.picker.render", fake_render):
            return [picker.next_card() for _ in range(n)]

    def test_each_film_once_per_round_never_twice_in_a_row(self):
        films = {f: [q(i, f) for i in range(5)] for f in (A, B, C)}
        for seed in range(20):
            shown = [film for film, _ in self.picks(self.picker(films, seed), 12)]
            for start in range(0, 12, 3):
                self.assertEqual(set(shown[start:start + 3]), {A, B, C})
            self.assertTrue(all(x != y for x, y in zip(shown, shown[1:])))

    def test_no_quote_repeats_until_all_shown(self):
        films = {A: [q(i, A) for i in range(4)]}
        shown = [quote for _, quote in self.picks(self.picker(films), 8)]
        self.assertEqual(set(shown[:4]), set(films[A]))
        self.assertEqual(set(shown[4:]), set(films[A]))

    def test_skips_too_short_and_too_long_quotes(self):
        films = {A: ["Too short.", "x " * 200, q(1, A)]}
        shown = {quote for _, quote in self.picks(self.picker(films), 3)}
        self.assertEqual(shown, {q(1, A)})

    def test_skips_films_without_quotes_or_offline(self):
        films = {A: [], B: QuoteSourceError("offline"), C: [q(1, C)]}
        with mock.patch("sys.stderr"):
            shown = {film for film, _ in self.picks(self.picker(films), 4)}
        self.assertEqual(shown, {C})

    def test_set_films_drops_and_adds(self):
        films = {f: [q(i, f) for i in range(3)] for f in (A, B, C)}
        picker = self.picker({A: films[A], B: films[B]})
        self.picks(picker, 1)
        picker.source = FakeSource(films)
        picker.set_films([B, C])
        shown = [film for film, _ in self.picks(picker, 5)]
        self.assertNotIn(A, shown)
        self.assertIn(C, shown)
        with self.assertRaises(ValueError):
            picker.set_films([])

    def test_no_quotes_anywhere(self):
        with self.assertRaises(NoQuotes):
            self.picks(self.picker({A: [], B: ["Too short."]}), 1)

    def test_renders_a_real_card_and_drops_quotes_that_dont_fit(self):
        unfittable = "W" * 80  # one word wider than the card at any size
        picker = self.picker({A: [unfittable, q(1, A)]})
        for _ in range(3):
            image = picker.next_card()
            self.assertIsInstance(image, Image.Image)
            self.assertEqual(image.size, (WIDTH, HEIGHT))
        self.assertIn(unfittable, picker._unfit)


if __name__ == "__main__":
    unittest.main()
