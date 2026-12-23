"""From routes and forecasts to a recommendation.

Checkpoints lie every 10, 25 or 50 miles, plus one at the destination. Each stands for the
road up to halfway to its neighbours, so the miles per risk level add up to the whole route.
"""

from collections.abc import Callable, Sequence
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


# What decides between two routes, in this order. No-travel miles come first because such a
# route can't be driven at all. Miles are compared as whole miles and the average in tenths,
# so that a difference nobody would notice doesn't outweigh hours of driving.
CRITERIA: tuple[tuple[str, Callable[[Assessed], float]], ...] = (
    ("no-travel miles", lambda a: round(a.miles_at(NO_TRAVEL))),
    ("severe miles", lambda a: round(a.miles_at(SEVERE))),
    ("high-risk miles", lambda a: round(a.miles_at(HIGH))),
    ("average risk", lambda a: round(a.average_risk, 1)),
    ("minutes", lambda a: round((a.arrival - a.checkpoints[0].eta) / 60)),
)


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
        layouts.append(miles)
        places += route.points_at(miles)
        etas += [start + elapsed(route.seconds_at(mile), trip.rest_stops) for mile in miles]

    # One request for every checkpoint of every route.
    ahead = iter(zip(places, etas, forecasts(places, min(etas), max(etas)), strict=True))
    assessed = []
    for route, miles in zip(routes, layouts, strict=True):
        edges = [0.0, *((a + b) / 2 for a, b in pairwise(miles)), route.length]
        checkpoints = []
        for mile, (begin, end) in zip(miles, pairwise(edges), strict=True):
            point, eta, forecast = next(ahead)
            weather = forecast.at(eta)
            risk = assess(weather, trip.load_lb)
            checkpoints.append(
                Checkpoint(mile, point, eta, forecast.timezone, weather, risk, begin, end)
            )
        assessed.append(Assessed(route, checkpoints))
    ranked = rank(assessed)
    return ranked, explain(ranked)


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


def rank(routes: Sequence[Assessed]) -> list[Assessed]:
    return sorted(routes, key=lambda route: [measure(route) for _, measure in CRITERIA])


def explain(ranked: Sequence[Assessed]) -> str:
    """Why the first route wins, in words a driver can check against the numbers.

    The route a driver would take without the weather is the fastest one, so that is the
    one to compare with.
    """
    best, *others = ranked
    if not best.drivable:
        return (
            "Every route has a stretch where the rules say no travel. "
            "Don't leave at this time; try a later departure."
        )
    if not others:
        return "The routing service knows only this route between these places."
    minutes = CRITERIA[-1][1]
    fastest = min(ranked, key=minutes)
    saved = minutes(best) - minutes(fastest)
    if saved == 0:
        return "It is the fastest route, and none of the others is safer."

    faster = f"Route {'ABC'[ranked.index(fastest)]} is {_time(saved)} faster"
    for name, measure in CRITERIA:
        mine, theirs = measure(best), measure(fastest)
        if mine < theirs:
            if name == "average risk":
                return f"{faster}, but its average risk is higher: {theirs:.1f} against {mine:.1f}."
            return f"{faster}, but it has {theirs} {name} against {mine} here."
    raise AssertionError("A route that is no safer and slower can't be ranked first.")


def _time(minutes: float) -> str:
    hours, rest = divmod(round(minutes), 60)
    return f"{hours} h {rest} min" if hours else f"{rest} min"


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
