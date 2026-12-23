"""The risk around the routes for the 48 hours after departure, as a grid."""

from dataclasses import dataclass
from math import ceil, cos, floor, hypot, radians

from .geo import MILES_PER_DEGREE, Point
from .planner import Trip, prepare
from .risk import assess
from .weather import HOUR, forecasts

HOURS = 48
MAX_CELLS = 180  # every cell is one call to the weather service
STEPS = (0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5, 0.6, 0.75, 1.0, 1.25, 1.5, 2.0)  # degrees


@dataclass(frozen=True)
class Heatmap:
    start: float  # UTC timestamp of hour 0
    reach: float  # how far the corridor extends to each side, in miles
    step: float  # grid size in degrees
    corridor: list[Point]
    cells: dict[tuple[int, int], list[float]]  # (row, column) to one score per hour


def build(trip: Trip) -> Heatmap:
    routes, start = prepare(trip)
    longest = max(route.length for route in routes)
    reach = min(max(0.06 * longest, 25), 60)
    corridor = []
    for route in routes:
        count = ceil(route.length / (reach / 3))
        corridor += route.points_at(route.length * i / count for i in range(count + 1))

    for step in STEPS:
        squares = grid(corridor, reach, step)
        if len(squares) <= MAX_CELLS:
            break
    places = [(row * step, column * step) for row, column in squares]
    ahead = forecasts(places, start, start + HOURS * HOUR)
    cells = {
        square: [
            assess(forecast.at(start + hour * HOUR), trip.load_lb).score
            for hour in range(HOURS + 1)
        ]
        for square, forecast in zip(squares, ahead, strict=True)
    }
    return Heatmap(start, reach, step, corridor, cells)


def grid(corridor: list[Point], reach: float, step: float) -> list[tuple[int, int]]:
    """The grid points within `reach` miles of the corridor, as (row, column)."""
    found = set()
    for lat, lon in corridor:
        up = MILES_PER_DEGREE
        across = MILES_PER_DEGREE * cos(radians(lat))
        rows = range(ceil((lat - reach / up) / step), floor((lat + reach / up) / step) + 1)
        columns = range(
            ceil((lon - reach / across) / step), floor((lon + reach / across) / step) + 1
        )
        found.update(
            (row, column)
            for row in rows
            for column in columns
            if hypot((row * step - lat) * up, (column * step - lon) * across) <= reach
        )
    return sorted(found)
