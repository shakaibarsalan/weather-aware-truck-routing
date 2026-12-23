"""Three route options for a truck, from free routing services.

Valhalla's truck profile comes first: it knows weight limits and truck speeds, but the
public server stops at about 930 miles, detours included. Longer trips go to OSRM, which has
no distance limit and no truck profile. Either service may know fewer than three routes, so
the rest are found by asking for a route over a big road to one side of the main one.
"""

import hashlib
import re
from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from itertools import batched, pairwise
from math import atan2, cos, degrees, radians, sin

from django.core.cache import cache

from .errors import TripError
from .geo import Point, decode_polyline, distance, interpolate, simplify
from .services import fetch_json

WANTED = 3
TRUCK_PROFILE_MAX_MILES = 830  # as the crow flies
EMPTY_TRUCK_LB = 35_000  # tractor and trailer without a load
TOP_SPEED_KMH = 105  # 65 mph, the usual limit for US trucks
LINE_TOLERANCE = 0.02  # miles; the services send far more points than a map can show
CACHE_SECONDS = 24 * 3600
BIG_ROADS = {"min_road_class": "trunk"}  # motorways and the main US highways

# Where to look for another corridor: how far along the main route, and how far to its left
# or right as a share of the trip length. The first ones usually do.
SIDES = (
    (1 / 2, 0.15), (1 / 2, -0.15),
    (1 / 2, 0.25), (1 / 2, -0.25),
    (1 / 3, 0.12), (1 / 3, -0.12),
    (2 / 3, 0.12), (2 / 3, -0.12),
)  # fmt: skip
MAX_DETOUR = 1.45  # no route may take longer than this many times the fastest
MAX_SHARED = 0.80  # two routes sharing more road than this count as the same
MAX_SHARED_AT_LAST = 0.95  # unless there is only one good road between the two places


@dataclass(frozen=True)
class Step:
    """A piece of a route on one road, as the routing services describe it."""

    points: Sequence[Point]
    miles: float
    seconds: float
    road: str


@dataclass(frozen=True)
class Route:
    """A line, with the distance and driving time from the start at every point on it."""

    points: tuple[Point, ...]
    miles: tuple[float, ...]
    seconds: tuple[float, ...]
    name: str
    truck_profile: bool
    roads: tuple[tuple[str, float], ...] = ()  # with their miles, the longest first

    @property
    def length(self) -> float:
        return self.miles[-1]

    @property
    def duration(self) -> float:
        return self.seconds[-1]

    def seconds_at(self, mile: float) -> float:
        return interpolate(self.miles, self.seconds, mile)

    def points_at(self, miles: Iterable[float]) -> list[Point]:
        lats, lons = zip(*self.points, strict=True)
        return [(interpolate(self.miles, lats, m), interpolate(self.miles, lons, m)) for m in miles]

    def line_between(self, start: float, end: float) -> list[Point]:
        """The part of the line between two miles, with its exact ends."""
        first, last = self.points_at([start, end])
        inside = self.points[bisect_right(self.miles, start) : bisect_left(self.miles, end)]
        return [first, *inside, last]


def find_routes(origin: Point, destination: Point, load_lb: float) -> list[Route]:
    """Up to three clearly different routes, the fastest first."""
    text = f"{origin} {destination} {round(load_lb, -3)}"
    key = "routes:" + hashlib.sha256(text.encode()).hexdigest()
    routes = cache.get(key)
    if routes is None:
        routes = _search(origin, destination, load_lb)
        cache.set(key, routes, CACHE_SECONDS)
    return routes


def _search(origin: Point, destination: Point, load_lb: float) -> list[Route]:
    if distance(origin, destination) <= TRUCK_PROFILE_MAX_MILES:
        try:
            return _collect(_Valhalla(load_lb), origin, destination)
        except TripError:
            pass  # the truck server is down or refuses: the general one is better than nothing
    return _collect(_Osrm(), origin, destination)


def _collect(service: "_Valhalla | _Osrm", origin: Point, destination: Point) -> list[Route]:
    candidates = service.direct(origin, destination)
    routes = _different(candidates, MAX_SHARED)
    # Left and right at the same time, because each answer takes a second or two.
    for pair in batched(_side_points(origin, destination, candidates[0]), 2):
        if len(routes) == WANTED:
            break
        with ThreadPoolExecutor(2) as pool:
            found = pool.map(lambda side: service.through(origin, side, destination), pair)
        candidates += [route for route in found if route]
        routes = _different(candidates, MAX_SHARED)
    if len(routes) < WANTED:
        routes = _different(candidates, MAX_SHARED_AT_LAST)
    return _named_apart(sorted(routes, key=lambda route: route.duration))


def _side_points(origin: Point, destination: Point, main: Route) -> Iterator[Point]:
    """Points to the left and right of the main route, in the order of SIDES."""
    middles = main.points_at(along * main.length for along, _ in SIDES)
    for (lat, lon), (_, share) in zip(middles, SIDES, strict=True):
        squeeze = cos(radians(lat))
        north = destination[0] - origin[0]
        east = (destination[1] - origin[1]) * squeeze
        yield lat + east * share, lon - north * share / squeeze


def _different(candidates: Sequence[Route], max_shared: float) -> list[Route]:
    """Up to three of the candidates, without long detours, dead ends and near copies."""
    fastest = min(route.duration for route in candidates)
    routes: list[Route] = []
    for route in candidates:
        if route.duration > MAX_DETOUR * fastest or _doubles_back(route):
            continue
        if all(_shared(route, other) <= max_shared for other in routes):
            routes.append(route)
        if len(routes) == WANTED:
            break
    return routes


def _named_apart(routes: Sequence[Route]) -> list[Route]:
    """Give routes with the same two main roads names that tell them apart."""
    main_roads = [{road for road, _ in route.roads[:2]} for route in routes]
    named = []
    for route, main in zip(routes, main_roads, strict=True):
        if main_roads.count(main) > 1 and len(route.roads) > 1:
            others = [dict(other.roads) for other in routes if other is not route]

            def extra(road: tuple[str, float], others=others) -> float:
                return road[1] - max(other.get(road[0], 0) for other in others)

            longest = route.roads[0]
            special = max((road for road in route.roads if road != longest), key=extra)
            route = replace(route, name=_name([longest, special]))
        named.append(route)
    return named


def _name(roads: Sequence[tuple[str, float]]) -> str:
    return "via " + " and ".join(road for road, _ in roads) if roads else "Local roads"


def _cells(route: Route) -> list[tuple[int, int]]:
    """The route as squares of about a mile, in driving order."""
    count = int(route.length / 0.5) + 1
    points = route.points_at(i * 0.5 for i in range(count))
    return [(round(lat / 0.015), round(lon / 0.015)) for lat, lon in points]


def _shared(route: Route, other: Route) -> float:
    """The share of a route that runs along another one."""
    near = {(x + dx, y + dy) for x, y in _cells(other) for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
    cells = _cells(route)
    return sum(cell in near for cell in cells) / len(cells)


def _doubles_back(route: Route) -> bool:
    """True if a route drives out to a side point and returns on the same road."""
    last_seen: dict[tuple[int, int], int] = {}
    repeats = 0
    cells = _cells(route)
    for i, cell in enumerate(cells):
        if i - last_seen.get(cell, i) > 6:
            repeats += 1
        last_seen[cell] = i
    return repeats > 0.03 * len(cells)


def _join(steps: Iterable[Step], truck_profile: bool) -> Route:
    """Put the pieces together, spreading each piece's time evenly over its length."""
    points: list[Point] = []
    miles, seconds = [0.0], [0.0]
    by_road: Counter[str] = Counter()
    for step in steps:
        if not points:
            points.append(step.points[0])
        lengths = [distance(a, b) for a, b in pairwise(step.points)]
        total = sum(lengths)
        for point, length in zip(step.points[1:], lengths, strict=True):
            if length:
                points.append(point)
                miles.append(miles[-1] + step.miles * length / total)
                seconds.append(seconds[-1] + step.seconds * length / total)
        by_road[step.road] += step.miles
    by_road.pop("", None)
    roads = tuple(by_road.most_common())
    keep = simplify(points, LINE_TOLERANCE)
    return Route(
        points=tuple(points[i] for i in keep),
        miles=tuple(miles[i] for i in keep),
        seconds=tuple(seconds[i] for i in keep),
        name=_name(roads[:2]),
        truck_profile=truck_profile,
        roads=roads,
    )


def _short_name(road: str) -> str:
    """'I 80 West' becomes 'I-80'; names that aren't numbers stay as they are."""
    number = re.match(r"(I|US|[A-Z]{2}) (\d+\w?)\b", road)
    return f"{number[1]}-{number[2]}" if number else road


class _Valhalla:
    """The public Valhalla server of the German OpenStreetMap association (FOSSGIS)."""

    URL = "https://valhalla1.openstreetmap.de/route"

    def __init__(self, load_lb: float):
        self.truck = {
            "weight": round((EMPTY_TRUCK_LB + load_lb) / 2204.62, 1),  # metric tons
            "top_speed": TOP_SPEED_KMH,
        }

    def direct(self, origin: Point, destination: Point) -> list[Route]:
        answer = self._ask([_place(origin), _place(destination)], alternates=WANTED - 1)
        trips = [answer["trip"], *(a["trip"] for a in answer.get("alternates", []))]
        return [self._route(trip) for trip in trips]

    def through(self, origin: Point, via: Point, destination: Point) -> Route | None:
        """A route over a big road near `via`, or None if there isn't one."""
        side = _place(via) | {
            "type": "through",
            "radius": 400,  # metres, so that both directions of the road are candidates
            "search_filter": BIG_ROADS,
        }
        try:
            answer = self._ask([_place(origin), side, _place(destination)])
        except TripError:
            return None
        return self._route(answer["trip"])

    def _ask(self, stops: list[dict], **options) -> dict:
        body = {
            "locations": stops,
            "costing": "truck",
            "costing_options": {"truck": self.truck},
            "units": "miles",
            "directions_type": "maneuvers",
            **options,
        }
        return fetch_json("truck routing", self.URL, body=body, timeout=12)

    @staticmethod
    def _route(trip: dict) -> Route:
        def steps() -> Iterator[Step]:
            for leg in trip["legs"]:
                shape = decode_polyline(leg["shape"])
                for move in leg["maneuvers"]:
                    points = shape[move["begin_shape_index"] : move["end_shape_index"] + 1]
                    if len(points) > 1:
                        road = _short_name(move.get("street_names", [""])[0])
                        yield Step(points, move["length"], move["time"], road)

        return _join(steps(), truck_profile=True)


class _Osrm:
    """The public OSRM demo server."""

    URL = "https://router.project-osrm.org/route/v1/driving/"
    LOCATE = "https://valhalla1.openstreetmap.de/locate"

    def direct(self, origin: Point, destination: Point) -> list[Route]:
        answer = self._ask([origin, destination], alternatives=WANTED)
        return [self._route(route) for route in answer["routes"]]

    def through(self, origin: Point, via: Point, destination: Point) -> Route | None:
        try:
            side = self._big_road_near(via)
            if side is None:
                return None
            # Only roads heading towards the destination, not the opposite carriageway.
            heading = f";{_bearing(origin, destination)},85;"
            answer = self._ask([origin, side, destination], bearings=heading)
        except TripError:
            return None
        return self._route(answer["routes"][0])

    def _big_road_near(self, via: Point) -> Point | None:
        place = _place(via) | {"search_filter": BIG_ROADS}
        body = {"locations": [place], "costing": "truck"}
        edges = fetch_json("truck routing", self.LOCATE, body=body)[0]["edges"]
        return (edges[0]["correlated_lat"], edges[0]["correlated_lon"]) if edges else None

    def _ask(self, stops: list[Point], **options) -> dict:
        path = ";".join(f"{lon:.5f},{lat:.5f}" for lat, lon in stops)
        params = {"overview": "false", "steps": "true", "geometries": "polyline6", **options}
        return fetch_json("routing", self.URL + path, params=params)

    @staticmethod
    def _route(route: dict) -> Route:
        def steps() -> Iterator[Step]:
            for leg in route["legs"]:
                for step in leg["steps"]:
                    points = decode_polyline(step["geometry"])
                    if len(points) > 1:
                        road = _short_name((step.get("ref") or step["name"]).split(";")[0].strip())
                        yield Step(points, step["distance"] / 1609.344, step["duration"], road)

        return _join(steps(), truck_profile=False)


def _place(point: Point) -> dict:
    return {"lat": round(point[0], 5), "lon": round(point[1], 5)}


def _bearing(a: Point, b: Point) -> int:
    """The compass direction from a to b, in whole degrees."""
    lat_a, lat_b, east = radians(a[0]), radians(b[0]), radians(b[1] - a[1])
    x = sin(east) * cos(lat_b)
    y = cos(lat_a) * sin(lat_b) - sin(lat_a) * cos(lat_b) * cos(east)
    return round(degrees(atan2(x, y))) % 360
