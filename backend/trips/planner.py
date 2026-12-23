"""From routes and forecasts to a recommendation.

Checkpoints lie every 10, 25 or 50 miles, plus one at the destination. Each stands for the
road up to halfway to its neighbours, so the miles per risk level add up to the whole route.
"""

from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from itertools import groupby, pairwise
from math import ceil

from .geo import Point
from .risk import NO_TRAVEL, Risk, Weather, assess
from .routing import Route, find_routes
from .weather import HOUR, forecasts, timezone_at

HIGH, SEVERE = 2, 3

# US hours of service: 30 minutes off after 8 hours of driving, 10 hours off after 11.
SHIFT = 11 * HOUR
SHIFT_BREAK_AFTER = 8 * HOUR
SHORT_BREAK = 0.5 * HOUR
NIGHT_REST = 10 * HOUR


@dataclass(frozen=True)
class Trip:
    origin: Point
    destination: Point
    depart: datetime  # wall-clock time at the origin, without a time zone
    load_lb: int
    every: int  # miles between checkpoints
    rest_stops: bool = False


@dataclass(frozen=True)
class Checkpoint:
    mile: float
    point: Point
    eta: float  # UTC timestamp
    timezone: str
    weather: Weather
    risk: Risk
    start: float  # the road this checkpoint stands for, from mile
    end: float  # to mile
    rest: float = 0.0  # seconds the truck stood still since the checkpoint before


@dataclass(frozen=True)
class Assessed:
    """A route with its checkpoints."""

    route: Route
    checkpoints: Sequence[Checkpoint]

    def miles_at(self, level: int) -> float:
        return sum(c.end - c.start for c in self.checkpoints if c.risk.level == level)

    @property
    def average_risk(self) -> float:
        """The average level, weighted by miles: 0 is all low, 4 is all no travel."""
        total = sum(c.risk.level * (c.end - c.start) for c in self.checkpoints)
        return total / self.route.length

    @property
    def drivable(self) -> bool:
        return all(c.risk.level < NO_TRAVEL for c in self.checkpoints)

    @property
    def arrival(self) -> float:
        return self.checkpoints[-1].eta


# These miles decide between two routes, in this order. No-travel miles come first, because
# such a route can't be driven at all.
DECIDING_MILES = (("no-travel", NO_TRAVEL), ("severe", SEVERE), ("high-risk", HIGH))

# After that the average risk decides, if it differs by at least this much. The same 25 windy
# miles give a longer route the lower average, and that alone is no reason for a detour.
CLEAR_DIFFERENCE = 0.1


def prepare(trip: Trip) -> tuple[list[Route], float]:
    """The routes and the departure as a UTC timestamp."""
    with ThreadPoolExecutor(1) as pool:
        zone = pool.submit(timezone_at, trip.origin)
        routes = find_routes(trip.origin, trip.destination, trip.load_lb)
        return routes, trip.depart.replace(tzinfo=zone.result()).timestamp()


def plan(trip: Trip) -> tuple[list[Assessed], str]:
    """The routes from best to worst, and why the first one is the best."""
    routes, start = prepare(trip)
    places: list[Point] = []
    etas: list[float] = []
    layouts = []
    for route in routes:
        miles = checkpoint_miles(route.length, trip.every)
        driving = [route.seconds_at(mile) for mile in miles]
        layouts.append((miles, rests(driving, trip.rest_stops)))
        places += route.points_at(miles)
        etas += [start + elapsed(seconds, trip.rest_stops) for seconds in driving]

    # One request for every checkpoint of every route.
    ahead = iter(zip(places, etas, forecasts(places, min(etas), max(etas)), strict=True))
    assessed = []
    for route, (miles, stops) in zip(routes, layouts, strict=True):
        edges = [0.0, *((a + b) / 2 for a, b in pairwise(miles)), route.length]
        checkpoints = []
        for mile, rest, (begin, end) in zip(miles, stops, pairwise(edges), strict=True):
            point, eta, forecast = next(ahead)
            weather = forecast.at(eta)
            risk = assess(weather, trip.load_lb)
            checkpoints.append(
                Checkpoint(mile, point, eta, forecast.timezone, weather, risk, begin, end, rest)
            )
        assessed.append(Assessed(route, checkpoints))
    ranked = rank(assessed)
    return ranked, explain(ranked) + warning(ranked[0], trip.every)


def checkpoint_miles(length: float, every: int) -> list[float]:
    """0, 25, 50 and so on, then the destination."""
    return [*(float(mile) for mile in range(0, ceil(length), every)), length]


def elapsed(driving: float, rest_stops: bool) -> float:
    """Seconds since departure after this much driving, with the legal rest if asked for."""
    if not rest_stops or not driving:
        return driving
    nights = ceil(driving / SHIFT) - 1
    this_shift = driving - nights * SHIFT
    short_breaks = nights + (this_shift > SHIFT_BREAK_AFTER)
    return driving + nights * NIGHT_REST + short_breaks * SHORT_BREAK


def rests(driving: Sequence[float], rest_stops: bool) -> list[float]:
    """How long the truck stood still just before each of these moments of the drive."""
    so_far = [elapsed(seconds, rest_stops) - seconds for seconds in driving]
    return [after - before for before, after in pairwise([0.0, *so_far])]


def rank(routes: Sequence[Assessed]) -> list[Assessed]:
    """From best to worst. The best is the fastest route, unless a slower one is safer."""
    left = sorted(routes, key=lambda route: route.arrival)
    ranked = []
    while left:
        best = left[0]
        for slower in left[1:]:
            if why_safer(slower, best):
                best = slower
        left.remove(best)
        ranked.append(best)
    return ranked


def why_safer(route: Assessed, other: Assessed) -> str | None:
    """What is wrong with the other route compared with this one, or None if nothing is."""
    for name, level in DECIDING_MILES:
        mine, theirs = round(route.miles_at(level)), round(other.miles_at(level))
        if mine != theirs:
            return f"it has {theirs} {name} miles against {mine} here" if mine < theirs else None
    mine, theirs = route.average_risk, other.average_risk
    if theirs - mine >= CLEAR_DIFFERENCE:
        return f"its average risk is higher: {theirs:.2f} against {mine:.2f}"
    return None


def explain(ranked: Sequence[Assessed]) -> str:
    """Why the first route wins, in words a driver can check against the numbers.

    Without the weather a driver would take the fastest route, so that is the one to
    compare with.
    """
    best = ranked[0]
    if not best.drivable:
        return "Every route has a stretch where the rules say no travel. Try a later departure."
    if len(ranked) == 1:
        return "The routing service knows only this route between these places."
    fastest = min(ranked, key=lambda route: route.arrival)
    if fastest is best:
        return "It is the fastest route, and none of the others is clearly safer."
    minutes = round((best.arrival - fastest.arrival) / 60)
    lead = f"{_time(minutes)} faster" if minutes else "just as fast"
    return f"Route {'ABC'[ranked.index(fastest)]} is {lead}, but {why_safer(best, fastest)}."


def warning(best: Assessed, every: int) -> str:
    """The best route can still be a bad one. Say so, and how to find out more."""
    severe = round(best.miles_at(SEVERE))
    if not severe or not best.drivable:
        return ""
    text = f" Still, {severe} of its miles are severe, so look at other departure times too."
    if every > 10:
        text += " Check every 10 miles, because wider steps can miss the worst stretch."
    return text


def _time(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    if not hours:
        return f"{rest} min"
    return f"{hours} h {rest} min" if rest else f"{hours} h"


def stretches(assessed: Assessed) -> list[tuple[int, list[Point]]]:
    """The route cut into lines of one risk level each, for colouring the map."""
    pieces = []
    for level, group in groupby(assessed.checkpoints, key=lambda c: c.risk.level):
        same = list(group)
        pieces.append((level, assessed.route.line_between(same[0].start, same[-1].end)))
    return pieces


def track(assessed: Assessed, rest_stops: bool, step: float = 2.0) -> list[tuple[float, Point]]:
    """Where the truck is, as seconds after departure and a point, every few miles."""
    route = assessed.route
    miles = [*(i * step for i in range(ceil(route.length / step))), route.length]
    times = [elapsed(route.seconds_at(mile), rest_stops) for mile in miles]
    return list(zip(times, route.points_at(miles), strict=True))
