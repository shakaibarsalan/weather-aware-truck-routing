"""The JSON the browser gets."""

from collections.abc import Callable
from dataclasses import asdict
from functools import wraps

from django.http import HttpRequest, JsonResponse
from django.views.decorators.http import require_GET

from . import heatmap as heat
from . import places as place_search
from . import planner
from .errors import TripError
from .forms import TripForm
from .geo import Point
from .planner import Assessed, Checkpoint, Trip
from .risk import LEVELS


def answers_trip(view: Callable[[Trip], dict]) -> Callable[[HttpRequest], JsonResponse]:
    """Read the trip from the query, and turn problems into messages for the form."""

    @require_GET
    @wraps(view)
    def wrapped(request: HttpRequest) -> JsonResponse:
        form = TripForm(request.GET)
        if not form.is_valid():
            errors = {name: messages[0] for name, messages in form.errors.items()}
            return JsonResponse({"errors": errors}, status=400)
        try:
            return JsonResponse(view(form.trip()))
        except TripError as problem:
            return JsonResponse({"errors": {"__all__": str(problem)}}, status=503)

    return wrapped


@require_GET
def places(request: HttpRequest) -> JsonResponse:
    text = request.GET.get("q", "").strip()
    try:
        return JsonResponse({"places": place_search.search(text) if len(text) > 1 else []})
    except TripError as problem:
        return JsonResponse({"errors": {"__all__": str(problem)}}, status=503)


@answers_trip
def plan(trip: Trip) -> dict:
    ranked, reason = planner.plan(trip)
    return {
        "recommended": "A" if ranked[0].drivable else None,
        "reason": reason,
        "depart": ranked[0].checkpoints[0].eta,
        "timezone": ranked[0].checkpoints[0].timezone,
        "routes": [_route(label, a, trip) for label, a in zip("ABC", ranked, strict=False)],
    }


@answers_trip
def heatmap(trip: Trip) -> dict:
    result = heat.build(trip)
    return {
        "start": result.start,
        "hours": heat.HOURS,
        "reach": result.reach,
        "step": result.step,
        "corridor": [_lon_lat(point) for point in result.corridor],
        "cells": [
            [row, column, *(round(score, 1) for score in scores)]
            for (row, column), scores in result.cells.items()
        ],
    }


def _route(label: str, assessed: Assessed, trip: Trip) -> dict:
    route = assessed.route
    return {
        "id": label,
        "name": route.name,
        "truck_profile": route.truck_profile,
        "miles": round(route.length, 1),
        "driving_seconds": round(route.duration),
        "arrival": assessed.arrival,
        "drivable": assessed.drivable,
        "average_risk": round(assessed.average_risk, 2),
        "miles_by_level": [round(assessed.miles_at(level), 1) for level in range(len(LEVELS))],
        "checkpoints": [_checkpoint(c) for c in assessed.checkpoints],
        "stretches": [
            {"level": level, "line": [_lon_lat(point) for point in line]}
            for level, line in planner.stretches(assessed)
        ],
        "track": [
            [round(seconds), *_lon_lat(point)]
            for seconds, point in planner.track(assessed, trip.rest_stops)
        ],
    }


def _checkpoint(checkpoint: Checkpoint) -> dict:
    weather = asdict(checkpoint.weather)
    return {
        "mile": round(checkpoint.mile, 1),
        "at": _lon_lat(checkpoint.point),
        "eta": round(checkpoint.eta),
        "timezone": checkpoint.timezone,
        "rest": round(checkpoint.rest),
        "level": checkpoint.risk.level,
        "cause": checkpoint.risk.cause,
        "wind": round(weather["wind"]),
        "gust": round(weather["gust"]),
        "rain": round(weather["rain"], 2),
        "snow": round(weather["snow"], 1),
    }


def _lon_lat(point: Point) -> list[float]:
    """Maps want longitude first."""
    return [round(point[1], 5), round(point[0], 5)]
