from django.test import SimpleTestCase

from trips.risk import LEVELS, Weather, assess


def level(load=20_000, **values) -> str:
    calm = {"wind": 0, "gust": 0, "rain": 0, "snow": 0}
    return LEVELS[assess(Weather(**calm | values), load).level]


class RuleTable(SimpleTestCase):
    """Every band of the table in the brief, at both of its ends."""

    def check(self, name: str, bands: dict[str, tuple[float, ...]]) -> None:
        for expected, values in bands.items():
            for value in values:
                with self.subTest(name=name, value=value):
                    self.assertEqual(level(**{name: value}), expected)

    def test_wind(self):
        self.check(
            "wind",
            {
                "low": (0, 24),
                "moderate": (25, 34),
                "high": (35, 44),
                "severe": (45, 54),
                "no_travel": (55, 90),
            },
        )

    def test_rain(self):
        self.check(
            "rain",
            {
                "low": (0, 0.09),
                "moderate": (0.10, 0.24),
                "high": (0.25, 0.49),
                "severe": (0.50, 1.00),
                "no_travel": (1.01, 3),
            },
        )

    def test_snow(self):
        self.check(
            "snow",
            {
                "low": (0, 0.4),
                "moderate": (0.5, 0.9),
                "high": (1.0, 1.9),
                "severe": (2.0, 3.0),
                "no_travel": (3.1, 6),
            },
        )


class LoadRules(SimpleTestCase):
    def test_55_mph_stops_every_load(self):
        for load in (0, 30_000, 45_000):
            self.assertEqual(level(load, wind=55), "no_travel")

    def test_45_mph_stops_more_than_30000_lb(self):
        self.assertEqual(level(30_000, wind=45), "severe")
        self.assertEqual(level(30_001, wind=45), "no_travel")
        self.assertEqual(level(30_001, wind=44), "high")

    def test_35_mph_is_severe_above_40000_lb(self):
        self.assertEqual(level(40_000, wind=35), "high")
        self.assertEqual(level(40_001, wind=35), "severe")
        self.assertEqual(level(40_001, wind=34), "moderate")

    def test_load_changes_nothing_for_rain_and_snow(self):
        self.assertEqual(level(45_000, rain=0.3), level(0, rain=0.3))
        self.assertEqual(level(45_000, snow=0.7), level(0, snow=0.7))


class Assessing(SimpleTestCase):
    def test_the_worst_of_the_three_counts_and_is_named(self):
        risk = assess(Weather(wind=30, gust=60, rain=0.6, snow=0.2), 0)
        self.assertEqual((LEVELS[risk.level], risk.cause), ("severe", "rain"))

    def test_the_class_fits_the_rounded_number_on_the_screen(self):
        self.assertEqual(level(wind=34.6), "high")  # shown as 35 mph
        self.assertEqual(level(rain=0.096), "moderate")  # shown as 0.10 in/hr

    def test_the_score_grows_inside_a_band_and_never_leaves_it(self):
        scores = [assess(Weather(w, w, 0, 0), 0).score for w in range(25, 35)]
        self.assertEqual(scores, sorted(scores))
        self.assertTrue(all(1 <= score < 2 for score in scores))
