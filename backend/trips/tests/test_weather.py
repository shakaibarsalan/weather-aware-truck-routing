from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase

from trips import weather
from trips.errors import TripError
from trips.weather import HOUR, MAX_PLACES, Forecast, forecasts

NOON = datetime(2026, 12, 24, 12, tzinfo=UTC).timestamp()


class ReadingAForecast(SimpleTestCase):
    forecast = Forecast(
        start=int(NOON),
        timezone="America/Chicago",
        wind=[10, 20, 40],
        gust=[15, 30, 55],
        rain=[0.0, 0.3, 0.1],
        snow=[0.0, 0.0, 2.0],
    )

    def test_wind_is_read_between_two_hours(self):
        self.assertEqual(self.forecast.at(NOON + HOUR / 4).wind, 12.5)

    def test_rain_and_snow_belong_to_the_hour_before_their_stamp(self):
        at_12_30 = self.forecast.at(NOON + HOUR / 2)
        at_13_30 = self.forecast.at(NOON + 1.5 * HOUR)
        self.assertEqual((at_12_30.rain, at_12_30.snow), (0.3, 0.0))
        self.assertEqual((at_13_30.rain, at_13_30.snow), (0.1, 2.0))

    def test_outside_the_forecast_is_an_error_and_not_calm_weather(self):
        for moment in (NOON - 1, NOON + 2 * HOUR):
            with self.assertRaises(TripError):
                self.forecast.at(moment)

    def test_a_gap_is_an_error_and_not_calm_weather(self):
        gap = Forecast(int(NOON), "UTC", [10, None], [1, 1], [0, 0], [0, 0])
        with self.assertRaises(TripError):
            gap.at(NOON)


class AskingForForecasts(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.start = (datetime.now(UTC) + timedelta(hours=1)).timestamp()

    def answer(self, name, url, *, params):
        self.asked.append(params["latitude"].split(","))
        one = {
            "timezone": "America/Chicago",
            "hourly": {
                "time": [0],
                "wind_speed_10m": [1],
                "wind_gusts_10m": [2],
                "rain": [0.1],
                "showers": [0.2],
                "snowfall": [0],
            },
        }
        return [one] * len(self.asked[-1])

    def ask(self, places):
        self.asked = []
        with patch.object(weather, "fetch_json", self.answer):
            return forecasts(places, self.start, self.start + HOUR)

    def test_neighbours_share_one_place_and_the_answer_is_kept(self):
        found = self.ask([(40.0, -90.0), (40.001, -90.001), (41.0, -90.0)])
        self.assertEqual(len(found), 3)
        self.assertEqual(self.asked, [["40.0", "41.0"]])
        self.ask([(40.0, -90.0)])
        self.assertEqual(self.asked, [])

    def test_steady_rain_and_showers_add_up(self):
        [found] = self.ask([(40.0, -90.0)])
        self.assertAlmostEqual(found.rain[0], 0.3)

    def test_a_long_trip_stays_within_the_free_limit(self):
        self.ask([(30 + i * 0.05, -90.0) for i in range(300)] * 1)
        self.assertEqual(sum(map(len, self.asked)), 300)
        self.ask([(30 + i * 0.01, -120 + i * 0.05) for i in range(900)])
        self.assertLessEqual(sum(map(len, self.asked)), MAX_PLACES)

    def test_too_far_ahead(self):
        far = (datetime.now(UTC) + timedelta(days=20)).timestamp()
        with self.assertRaisesMessage(TripError, "earlier departure"):
            forecasts([(40.0, -90.0)], far, far)
