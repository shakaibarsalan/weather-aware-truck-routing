"""The risk rules: weather and load in, risk level out.

A level is a number from 0 (low) to 4 (no travel). The load rules only move the wind
limits, so wind, rain and snow all go through the same function.
"""

from dataclasses import dataclass

LEVELS = ("low", "moderate", "high", "severe", "no_travel")
NO_TRAVEL = 4

# The values at which moderate, high, severe and no travel begin. Where two bands share
# an edge (0.25 in/hr of rain is in both moderate and high), the worse band wins.
RAIN_LIMITS = (0.10, 0.25, 0.50, 1.00)
SNOW_LIMITS = (0.5, 1.0, 2.0, 3.0)


@dataclass(frozen=True)
class Weather:
    wind: float  # sustained wind, mph
    gust: float  # shown to the driver, not part of the rules
    rain: float  # inches per hour
    snow: float  # inches per hour


@dataclass(frozen=True)
class Risk:
    level: int
    cause: str  # "wind", "rain" or "snow": whichever set the level
    score: float  # level plus how far into its band the value is, for smooth colours


def wind_limits(load_lb: float) -> tuple[float, float, float, float]:
    """Where the wind bands begin for this load, in mph.

    Over 40,000 lb, 35 mph is already severe. Over 30,000 lb, 45 mph is no travel.
    """
    if load_lb > 40_000:
        return 25, 35, 35, 45
    if load_lb > 30_000:
        return 25, 35, 45, 45
    return 25, 35, 45, 55


def assess(weather: Weather, load_lb: float) -> Risk:
    """The worst of the wind, rain and snow risk.

    Values are first rounded the way the rule table states them (whole mph, hundredths of
    an inch of rain, tenths of an inch of snow), so the class always fits the number shown.
    """
    scores = {
        "wind": _score(round(weather.wind), wind_limits(load_lb)),
        "rain": _score(round(weather.rain, 2), RAIN_LIMITS, top_included=False),
        "snow": _score(round(weather.snow, 1), SNOW_LIMITS, top_included=False),
    }
    cause = max(scores, key=scores.get)
    return Risk(level=int(scores[cause]), cause=cause, score=scores[cause])


def _score(value: float, limits: tuple[float, ...], top_included: bool = True) -> float:
    """The level as a whole number, plus the share of the band already used up.

    `top_included` is False for rain and snow: exactly 1.00 in/hr is still severe.
    """
    level = sum(value >= limit for limit in limits)
    if level == NO_TRAVEL and value == limits[-1] and not top_included:
        level = NO_TRAVEL - 1
    if level == NO_TRAVEL:
        return NO_TRAVEL + 0.5  # this band has no end, so call it halfway
    start = limits[level - 1] if level else 0.0
    end = limits[level]
    return level + min((value - start) / (end - start), 0.99)
