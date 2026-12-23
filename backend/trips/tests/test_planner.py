from datetime import datetime
from itertools import pairwise, product
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase

from trips import planner
from trips.planner import (
    Assessed,
    Checkpoint,
    Trip,
    checkpoint_miles,
    elapsed,
    explain,
    rank,
    rests,
    warning,
)
from trips.risk import Risk, Weather
from trips.routing import Route
from trips.weather import HOUR, Forecast

CALM = Weather(5, 8, 0, 0)


def straight(length: float, hours: float, name: str = "via I-80") -> Route:
    """A route due east along the 40th parallel."""
    return Route(((40, -100), (40, -100 + length / 53)), (0, length), (0, hours * HOUR), name, True)


def assessed(levels: list[int], hours: float) -> Assessed:
    """A route with 25 miles at each of the given levels."""
    points = [
        Checkpoint(
            25 * i,
            (40, -100),
            hours * HOUR * i / (len(levels) - 1),
            "UTC",
            CALM,
            Risk(level, "wind", level),
            25 * i,
            25 * (i + 1),
        )
        for i, level in enumerate(levels)
    ]
    return Assessed(straight(25 * len(levels), hours), points)


class Ranking(SimpleTestCase):
    """The order of the brief: severe miles, high miles, average risk, time."""

    def best(self, **routes: Assessed) -> str:
        first = rank(list(routes.values()))[0]
        return next(name for name, route in routes.items() if route is first)

    def test_a_route_that_can_be_driven_beats_one_that_cannot(self):
        self.assertEqual(
            self.best(closed=assessed([0, 4, 0], 3), severe=assessed([3, 3, 3], 9)), "severe"
        )

    def test_severe_miles_come_before_high_miles(self):
        self.assertEqual(
            self.best(severe=assessed([3, 0, 0], 3), high=assessed([2, 2, 2], 9)), "high"
        )

    def test_high_miles_come_before_the_average(self):
        self.assertEqual(
            self.best(high=assessed([2, 0, 0], 3), moderate=assessed([1, 1, 1], 9)), "moderate"
        )

    def test_the_average_comes_before_time(self):
        self.assertEqual(
            self.best(quick=assessed([1, 1, 0], 3), calm=assessed([1, 0, 0], 9)), "calm"
        )

    def test_a_longer_road_with_the_same_wind_is_not_safer(self):
        short, detour = assessed([1] + 9 * [0], 6), assessed([1] + 14 * [0], 9)
        self.assertLess(detour.average_risk, short.average_risk)
        self.assertEqual(self.best(short=short, detour=detour), "short")

    def test_time_decides_when_the_weather_is_the_same(self):
        self.assertEqual(
            self.best(slow=assessed([1, 0, 0], 9), quick=assessed([0, 0, 1], 3)), "quick"
        )


class Explaining(SimpleTestCase):
    def test_says_what_the_faster_route_costs(self):
        text = explain(rank([assessed([3, 0, 0], 3), assessed([0, 0, 0], 4.5)]))
        self.assertEqual(
            text, "Route B is 1 h 30 min faster, but it has 25 severe miles against 0 here."
        )

    def test_says_when_the_average_decided(self):
        text = explain(rank([assessed([1, 1, 0, 0], 3), assessed([0, 0, 0, 0], 4)]))
        self.assertIn("its average risk is higher: 0.50 against 0.00", text)

    def test_the_reason_always_fits_the_order(self):
        for levels in product(range(4), repeat=3):
            routes = [assessed([a, 0, b], 3 + i) for i, (a, b) in enumerate(pairwise([*levels, 1]))]
            ranked = rank(routes)
            fastest = min(routes, key=lambda route: route.arrival)
            if ranked[0] is not fastest:
                self.assertIsNotNone(planner.why_safer(ranked[0], fastest))
            self.assertNotIn("None", explain(ranked))

    def test_fastest_and_safest(self):
        text = explain(rank([assessed([0, 0, 0], 3), assessed([1, 0, 0], 4)]))
        self.assertIn("fastest route", text)

    def test_warns_when_the_best_route_is_still_severe(self):
        best = assessed([3, 0, 0], 3)
        self.assertIn("25 of its miles are severe", warning(best, every=10))
        self.assertNotIn("Check every 10 miles", warning(best, every=10))
        self.assertIn("Check every 10 miles", warning(best, every=25))
        self.assertEqual(warning(assessed([2, 1, 0], 3), every=25), "")
        self.assertEqual(warning(assessed([4, 3, 0], 3), every=25), "")

    def test_no_route_can_be_driven(self):
        self.assertIn(
            "Try a later departure", explain(rank([assessed([4, 0, 0], 3), assessed([0, 4, 0], 4)]))
        )


class Checkpoints(SimpleTestCase):
    def test_every_interval_and_the_destination(self):
        self.assertEqual(checkpoint_miles(60, 25), [0, 25, 50, 60])
        self.assertEqual(checkpoint_miles(50, 25), [0, 25, 50])
        self.assertEqual(len(checkpoint_miles(100, 10)), 11)

    def test_rest_stops(self):
        self.assertEqual(elapsed(20 * HOUR, rest_stops=False), 20 * HOUR)
        self.assertEqual(elapsed(8 * HOUR, rest_stops=True), 8 * HOUR)
        self.assertEqual(elapsed(9 * HOUR, rest_stops=True), 9.5 * HOUR)
        self.assertEqual(elapsed(11 * HOUR, rest_stops=True), 11.5 * HOUR)
        self.assertEqual(elapsed(12 * HOUR, rest_stops=True), 22.5 * HOUR)

    def test_rest_belongs_to_the_checkpoint_that_follows_it(self):
        driving = [hours * HOUR for hours in (0, 7.5, 8.5, 10.5, 11.5, 12.5)]
        self.assertEqual(rests(driving, rest_stops=False), [0] * 6)
        self.assertEqual(rests(driving, True), [0, 0, 0.5 * HOUR, 0, 10 * HOUR, 0])


class Planning(SimpleTestCase):
    """A whole plan with made-up services: 100 miles in 4 hours, and a storm that arrives."""

    zone = ZoneInfo("America/Denver")

    def plan(self, routes, every=25, load=20_000):
        trip = Trip((40, -100), (40, -98), datetime(2026, 12, 24, 8), load, every)
        with (
            patch.object(planner, "find_routes", return_value=routes),
            patch.object(planner, "timezone_at", return_value=self.zone),
            patch.object(planner, "forecasts", side_effect=self.storm_from_the_third_hour),
        ):
            return planner.plan(trip)

    def storm_from_the_third_hour(self, places, start, end):
        wind = [10, 10, 10, 40, 40, 40, 40]
        calm = [0] * len(wind)
        return [Forecast(int(start), "America/Denver", wind, wind, calm, calm)] * len(places)

    def test_weather_is_read_at_the_time_the_truck_gets_there(self):
        [slow], _ = self.plan([straight(100, 4)])
        self.assertEqual([c.risk.level for c in slow.checkpoints], [0, 0, 0, 2, 2])
        [quick], _ = self.plan([straight(100, 2)])
        self.assertEqual([c.risk.level for c in quick.checkpoints], [0, 0, 0, 0, 0])

    def test_departure_is_local_time_at_the_origin(self):
        [route], _ = self.plan([straight(100, 4)])
        leaves = datetime(2026, 12, 24, 8, tzinfo=self.zone).timestamp()
        self.assertEqual(route.checkpoints[0].eta, leaves)
        self.assertEqual(route.arrival, leaves + 4 * HOUR)

    def test_the_miles_add_up_to_the_route(self):
        for every in (10, 25, 50):
            [route], _ = self.plan([straight(112, 4)], every)
            self.assertAlmostEqual(sum(route.miles_at(level) for level in range(5)), 112)

    def test_a_heavy_load_changes_the_choice(self):
        routes = [straight(100, 4, "slow"), straight(110, 2.5, "quick")]
        ranked, _ = self.plan(routes, load=45_000)
        self.assertEqual(ranked[0].route.name, "quick")
        self.assertGreater(ranked[1].miles_at(3), 0)

    def test_lines_on_the_map_meet_and_cover_the_route(self):
        [route], _ = self.plan([straight(100, 4)])
        pieces = planner.stretches(route)
        self.assertEqual([level for level, _ in pieces], [0, 2])
        self.assertEqual(pieces[0][1][-1], pieces[1][1][0])
        self.assertEqual((pieces[0][1][0], pieces[-1][1][-1]), route.route.points)
