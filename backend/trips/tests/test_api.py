from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase

from trips import heatmap, places, planner
from trips.errors import TripError
from trips.weather import Forecast

from .test_planner import straight


def query(**changes) -> dict:
    tomorrow = datetime.now() + timedelta(days=1)
    return {
        "origin": "40,-100",
        "destination": "40,-97",
        "depart": f"{tomorrow:%Y-%m-%dT08:00}",
        "load": "42000",
        "every": "25",
        "rest": "",
    } | changes


def windy(places, start, end):
    hours = int((end - start) // 3600) + 3
    wind, none = [38] * hours, [0] * hours
    return [Forecast(int(start) - 60, "America/Chicago", wind, wind, none, none)] * len(places)


@patch.object(planner, "timezone_at", return_value=ZoneInfo("America/Chicago"))
class Endpoints(SimpleTestCase):
    def test_plan(self, _zone):
        routes = [straight(160, 3), straight(200, 4, "via US-6")]
        with (
            patch.object(planner, "find_routes", return_value=routes),
            patch.object(planner, "forecasts", side_effect=windy),
        ):
            answer = self.client.get("/api/plan", query())
        self.assertEqual(answer.status_code, 200)
        body = answer.json()
        self.assertEqual(body["recommended"], "A")
        self.assertIn("160 of its miles are severe", body["reason"])
        self.assertEqual([route["id"] for route in body["routes"]], ["A", "B"])
        first = body["routes"][0]
        self.assertEqual(first["miles_by_level"], [0, 0, 0, 160, 0])  # 38 mph with 42,000 lb
        self.assertEqual(first["checkpoints"][0]["at"], [-100, 40])
        self.assertEqual(first["track"][-1][0], 3 * 3600)

    def test_heatmap(self, _zone):
        with (
            patch.object(planner, "find_routes", return_value=[straight(160, 3)]),
            patch.object(heatmap, "forecasts", side_effect=windy),
        ):
            body = self.client.get("/api/heatmap", query()).json()
        self.assertLessEqual(len(body["cells"]), heatmap.MAX_CELLS)
        self.assertTrue(all(len(cell) == 2 + 49 for cell in body["cells"]))

    def test_what_the_form_refuses(self, _zone):
        wrong = {
            "origin": "Chicago",
            "destination": "",
            "depart": "2020-01-01T08:00",
            "load": "-5",
            "every": "7",
        }
        for field, value in wrong.items():
            with self.subTest(field=field):
                answer = self.client.get("/api/plan", query(**{field: value}))
                self.assertEqual(answer.status_code, 400)
                self.assertEqual(list(answer.json()["errors"]), [field])

    def test_same_place(self, _zone):
        answer = self.client.get("/api/plan", query(destination="40.01,-100"))
        self.assertIn("same place", answer.json()["errors"]["__all__"])

    def test_a_service_that_is_down_becomes_a_message(self, _zone):
        with patch.object(planner, "find_routes", side_effect=TripError("Try again.")):
            answer = self.client.get("/api/plan", query())
        self.assertEqual(
            (answer.status_code, answer.json()), (503, {"errors": {"__all__": "Try again."}})
        )


class PlaceSearch(SimpleTestCase):
    def test_labels(self):
        def feature(**properties):
            return {"properties": properties, "geometry": {"coordinates": [-87.6, 41.9]}}

        found = {
            "features": [
                feature(
                    name="Chicago", state="Illinois", country="United States", countrycode="US"
                ),
                feature(
                    housenumber="1",
                    street="Main Street",
                    city="Regina",
                    state="Saskatchewan",
                    country="Canada",
                    countrycode="CA",
                ),
            ]
        }
        with patch.object(places, "fetch_json", return_value=found):
            body = self.client.get("/api/places", {"q": "labels"}).json()
        self.assertEqual(
            [place["label"] for place in body["places"]],
            ["Chicago, Illinois", "1 Main Street, Regina, Saskatchewan, Canada"],
        )

    def test_one_letter_is_not_searched(self):
        self.assertEqual(self.client.get("/api/places", {"q": "c"}).json(), {"places": []})
