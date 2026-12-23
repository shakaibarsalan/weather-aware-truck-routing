from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase

from trips import routing
from trips.errors import TripError
from trips.routing import Route, Step, find_routes

DALLAS, ATLANTA = (32.78, -96.80), (33.75, -84.39)
NEW_YORK, LOS_ANGELES = (40.71, -74.01), (34.05, -118.24)


def bent(bend: float, seconds: float = 40_000) -> Route:
    """A route from Dallas to Atlanta that swings `bend` degrees north on the way."""
    points = [DALLAS, (33.2 + bend, -90.5), ATLANTA]
    return routing._join([Step(points, 780, seconds, "I 20")], truck_profile=True)


class FakeService:
    def __init__(self, direct, sides=()):
        self.found, self.sides, self.asked = direct, list(sides), 0

    def direct(self, origin, destination):
        if isinstance(self.found, Exception):
            raise self.found
        return self.found

    def through(self, origin, via, destination):
        self.asked += 1
        return self.sides.pop(0) if self.sides else None


class ThreeRoutes(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def find(self, truck, general=None, ends=(DALLAS, ATLANTA)):
        with (
            patch.object(routing, "_Valhalla", return_value=truck),
            patch.object(routing, "_Osrm", return_value=general),
        ):
            return find_routes(*ends, 40_000)

    def test_no_extra_questions_when_the_service_knows_three(self):
        service = FakeService([bent(0), bent(1), bent(-1)])
        self.assertEqual(len(self.find(service)), 3)
        self.assertEqual(service.asked, 0)

    def test_side_points_fill_the_gap(self):
        service = FakeService([bent(0)], [bent(1), bent(-1)])
        self.assertEqual(len(self.find(service)), 3)

    def test_near_copies_and_long_detours_do_not_count(self):
        copy, detour, good = bent(0.001), bent(2, seconds=90_000), bent(1)
        service = FakeService([bent(0), copy], [detour, None, good])
        found = self.find(service)
        self.assertEqual(len(found), 2)
        self.assertNotIn(copy, found)
        self.assertNotIn(detour, found)

    def test_the_search_stops_as_soon_as_there_are_three(self):
        service = FakeService([bent(0)], [bent(1), bent(-1), bent(2), bent(-2)])
        self.assertEqual(len(self.find(service)), 3)
        self.assertEqual(service.asked, 2)

    def test_fastest_first(self):
        service = FakeService([bent(0, 50_000), bent(1, 45_000), bent(-1, 48_000)])
        self.assertEqual([r.duration for r in self.find(service)], [45_000, 48_000, 50_000])

    def test_general_service_steps_in_when_the_truck_service_is_down(self):
        general = FakeService([bent(0), bent(1), bent(-1)])
        self.assertEqual(len(self.find(FakeService(TripError("down")), general)), 3)

    def test_long_trips_go_to_the_general_service(self):
        general = FakeService([bent(0), bent(1), bent(-1)])
        self.assertEqual(len(self.find(None, general, (NEW_YORK, LOS_ANGELES))), 3)

    def test_routes_on_the_same_main_roads_get_different_names(self):
        def on(**miles):
            steps = [Step([DALLAS, ATLANTA], m, m * 60, road) for road, m in miles.items()]
            return routing._join(steps, truck_profile=True)

        north, south, other = on(I40=300, I80=90, US6=60), on(I40=310, I80=80, US9=50), on(I10=400)
        names = [route.name for route in routing._named_apart([north, south, other])]
        self.assertEqual(names, ["via I40 and US6", "via I40 and US9", "via I10"])

    def test_out_and_back_is_not_a_route(self):
        there_and_back = [DALLAS, (33.2, -90.5), (36, -90.5), (33.2, -90.5), ATLANTA]
        route = routing._join([Step(there_and_back, 1100, 50_000, "")], truck_profile=True)
        self.assertTrue(routing._doubles_back(route))
        self.assertFalse(routing._doubles_back(bent(1)))


class ReadingTheServices(SimpleTestCase):
    # The line runs through (38.5, -120.2), (40.7, -120.95) and (43.252, -126.453).
    LINE = "_izlhA~rlgdF_{geC~ywl@_kwzCn`{nI"

    def test_valhalla(self):
        trip = {
            "legs": [
                {
                    "shape": self.LINE,
                    "maneuvers": [
                        {
                            "begin_shape_index": 0,
                            "end_shape_index": 1,
                            "length": 150,
                            "time": 9000,
                            "street_names": ["I 80 West", "US 6"],
                        },
                        {
                            "begin_shape_index": 1,
                            "end_shape_index": 2,
                            "length": 350,
                            "time": 18000,
                        },
                        {"begin_shape_index": 2, "end_shape_index": 2, "length": 0, "time": 0},
                    ],
                }
            ],
        }
        route = routing._Valhalla._route(trip)
        self.assertEqual((route.length, route.duration, route.name), (500, 27000, "via I-80"))
        self.assertAlmostEqual(route.seconds_at(75), 4500)
        self.assertAlmostEqual(route.seconds_at(325), 18000)

    def test_osrm(self):
        step = {
            "geometry": self.LINE,
            "distance": 804_672,
            "duration": 30_000,
            "ref": "I 40; US 66",
            "name": "Will Rogers Highway",
        }
        route = routing._Osrm._route({"legs": [{"steps": [step]}]})
        self.assertAlmostEqual(route.length, 500)
        self.assertEqual((route.duration, route.name), (30_000, "via I-40"))
