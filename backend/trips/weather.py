"""Hourly forecasts from Open-Meteo, for many places at once.

The free service counts every place as one call and allows 600 a minute. Places are
therefore rounded to small squares, shared between routes, and kept for half an hour.
"""

from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from math import floor
from zoneinfo import ZoneInfo

from django.core.cache import cache

from .errors import TripError
from .geo import Point
from .risk import Weather
from .services import fetch_json

URL = "https://api.open-meteo.com/v1/forecast"
FORECAST_DAYS = 16
CACHE_SECONDS = 30 * 60
PLACES_PER_CALL = 100
MAX_PLACES = 350  # per search, well inside the 600 a minute
SQUARES = (0.05, 0.1, 0.2, 0.3, 0.5, 1.0)  # degrees; about 3 to 70 miles

HOUR = 3600


@dataclass(frozen=True)
class Forecast:
    """The hourly forecast for one place. `start` is a UTC timestamp."""

    start: int
    timezone: str
    wind: Sequence[float]
    gust: Sequence[float]
    rain: Sequence[float]
    snow: Sequence[float]

    def at(self, timestamp: float) -> Weather:
        """The weather at one moment.

        Wind is a reading on the hour, so it is interpolated between two readings. Rain and
        snow are totals for the hour before their time stamp, so the hour that contains the
        moment is the one stamped after it.
        """
        hours = (timestamp - self.start) / HOUR
        before = floor(hours)
        after = before + 1
        if before < 0 or after >= len(self.wind):
            raise TripError("The weather forecast doesn't reach that far ahead.")
        values = (self.wind[before], self.wind[after], self.gust[after])
        if None in (*values, self.rain[after], self.snow[after]):
            raise TripError("The weather forecast has a gap at this time. Try another departure.")
        share = hours - before
        return Weather(
            wind=self.wind[before] * (1 - share) + self.wind[after] * share,
            gust=max(self.gust[before] or 0, self.gust[after]),
            rain=self.rain[after],
            snow=self.snow[after],
        )


def timezone_at(place: Point) -> ZoneInfo:
    """The time zone of a place, so that "8 AM" means 8 AM where the truck leaves."""
    key = f"zone:{place[0]:.2f}:{place[1]:.2f}"
    name = cache.get(key)
    if name is None:
        params = {"latitude": place[0], "longitude": place[1], "timezone": "auto"}
        name = fetch_json("weather", URL, params=params | {"forecast_days": 1})["timezone"]
        cache.set(key, name, 24 * HOUR)
    return ZoneInfo(name)


def forecasts(places: Sequence[Point], start: float, end: float) -> list[Forecast]:
    """One forecast per place, covering start to end (UTC timestamps)."""
    # Whole days in each place's own time zone, wide enough for any zone.
    first = datetime.fromtimestamp(start, UTC) - timedelta(hours=12)
    last = datetime.fromtimestamp(end, UTC) + timedelta(hours=15)
    if last.date() > (datetime.now(UTC) + timedelta(days=FORECAST_DAYS - 1)).date():
        raise TripError(
            f"Weather is forecast {FORECAST_DAYS} days ahead. Pick an earlier departure."
        )
    days = f"{first:%Y-%m-%d}", f"{last:%Y-%m-%d}"

    squares = _to_squares(places)
    keys = {square: f"weather:{square[0]}:{square[1]}:{days[0]}:{days[1]}" for square in squares}
    found = cache.get_many(set(keys.values()))
    missing = [square for square in dict.fromkeys(squares) if keys[square] not in found]
    chunks = [missing[i : i + PLACES_PER_CALL] for i in range(0, len(missing), PLACES_PER_CALL)]
    if chunks:
        with ThreadPoolExecutor(len(chunks)) as pool:
            answers = pool.map(lambda chunk: _fetch(chunk, days), chunks)
            fresh = {
                keys[square]: forecast
                for chunk, answer in zip(chunks, answers, strict=True)
                for square, forecast in zip(chunk, answer, strict=True)
            }
        cache.set_many(fresh, CACHE_SECONDS)
        found |= fresh
    return [found[keys[square]] for square in squares]


def _to_squares(places: Iterable[Point]) -> list[Point]:
    """Round places to the smallest squares that keep the search within the free limit."""
    places = list(places)
    for size in SQUARES:
        squares = [
            (round(round(lat / size) * size, 2), round(round(lon / size) * size, 2))
            for lat, lon in places
        ]
        if len(set(squares)) <= MAX_PLACES:
            break
    return squares


def _fetch(places: Sequence[Point], days: tuple[str, str]) -> list[Forecast]:
    params = {
        "latitude": ",".join(str(lat) for lat, _ in places),
        "longitude": ",".join(str(lon) for _, lon in places),
        "hourly": "wind_speed_10m,wind_gusts_10m,rain,showers,snowfall",
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "timeformat": "unixtime",
        "timezone": "auto",
        "start_date": days[0],
        "end_date": days[1],
    }
    answer = fetch_json("weather", URL, params=params)
    return [_read(place) for place in (answer if isinstance(answer, list) else [answer])]


def _read(place: dict) -> Forecast:
    hourly = place["hourly"]
    # Open-Meteo reports steady rain and showers separately; the road gets both.
    rain = [
        None if steady is None or showers is None else steady + showers
        for steady, showers in zip(hourly["rain"], hourly["showers"], strict=True)
    ]
    return Forecast(
        start=hourly["time"][0],
        timezone=place["timezone"],
        wind=hourly["wind_speed_10m"],
        gust=hourly["wind_gusts_10m"],
        rain=rain,
        snow=hourly["snowfall"],
    )
