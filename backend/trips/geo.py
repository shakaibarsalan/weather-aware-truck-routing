"""Geometry helpers. A point is (lat, lon) in degrees; distances are miles."""

from bisect import bisect_right
from collections.abc import Sequence
from math import asin, cos, hypot, radians, sin, sqrt

Point = tuple[float, float]

EARTH_RADIUS_MILES = 3958.8
MILES_PER_DEGREE = 69.0


def distance(a: Point, b: Point) -> float:
    """Great-circle distance between two points."""
    lat_a, lat_b = radians(a[0]), radians(b[0])
    half_lat = (lat_b - lat_a) / 2
    half_lon = radians(b[1] - a[1]) / 2
    h = sin(half_lat) ** 2 + cos(lat_a) * cos(lat_b) * sin(half_lon) ** 2
    return 2 * EARTH_RADIUS_MILES * asin(sqrt(h))


def interpolate(xs: Sequence[float], ys: Sequence[float], x: float) -> float:
    """The value of y at x on the line through (xs, ys). xs must not go down."""
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    right = bisect_right(xs, x)
    left = right - 1
    share = (x - xs[left]) / (xs[right] - xs[left])
    return ys[left] + (ys[right] - ys[left]) * share


def decode_polyline(text: str) -> list[Point]:
    """Decode the compact line format (six decimals) that Valhalla and OSRM send."""
    points, lat, lon, i = [], 0, 0, 0
    while i < len(text):
        deltas = []
        for _ in range(2):
            shift = value = 0
            while True:
                byte = ord(text[i]) - 63
                i += 1
                value |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            deltas.append(~(value >> 1) if value & 1 else value >> 1)
        lat, lon = lat + deltas[0], lon + deltas[1]
        points.append((lat / 1e6, lon / 1e6))
    return points


def simplify(points: Sequence[Point], tolerance: float) -> list[int]:
    """Which points to keep so that the line moves by at most `tolerance` miles.

    This is the Ramer-Douglas-Peucker method with a stack instead of recursion,
    because a long route has more points than Python allows nested calls.
    """
    if len(points) < 3:
        return list(range(len(points)))
    squeeze = cos(radians(points[0][0]))
    flat = [(lon * squeeze * MILES_PER_DEGREE, lat * MILES_PER_DEGREE) for lat, lon in points]
    keep = {0, len(points) - 1}
    stack = [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        (x1, y1), (x2, y2) = flat[first], flat[last]
        dx, dy = x2 - x1, y2 - y1
        length = hypot(dx, dy)
        farthest, worst = 0.0, None
        for i in range(first + 1, last):
            x, y = flat[i]
            across = abs(dx * (y1 - y) - dy * (x1 - x))
            off = across / length if length else hypot(x - x1, y - y1)
            if off > farthest:
                farthest, worst = off, i
        if worst is not None and farthest > tolerance:
            keep.add(worst)
            stack += [(first, worst), (worst, last)]
    return sorted(keep)
