"""Checks what comes in from the browser."""

from datetime import datetime, timedelta

from django import forms

from .geo import Point, distance
from .planner import Trip

MIN_TRIP_MILES = 5


class PointField(forms.CharField):
    """'41.8781,-87.6298' as a (lat, lon) point."""

    def clean(self, value: str) -> Point:
        try:
            lat, lon = (float(part) for part in super().clean(value).split(","))
        except ValueError:
            raise forms.ValidationError("Pick a place from the list.") from None
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise forms.ValidationError("This place isn't on the map.")
        return round(lat, 4), round(lon, 4)


class TripForm(forms.Form):
    origin = PointField(error_messages={"required": "Where does the truck start?"})
    destination = PointField(error_messages={"required": "Where does it go?"})
    depart = forms.CharField(error_messages={"required": "When does it leave?"})
    load = forms.IntegerField(min_value=0, max_value=80_000)
    every = forms.TypedChoiceField(choices=[(10, 10), (25, 25), (50, 50)], coerce=int)
    rest = forms.BooleanField(required=False)

    def clean_depart(self) -> datetime:
        """The wall-clock time at the origin; its time zone is looked up later."""
        try:
            depart = datetime.fromisoformat(self.cleaned_data["depart"])
        except ValueError:
            raise forms.ValidationError("This isn't a date and time.") from None
        # No place on earth is more than 14 hours from UTC, so this can't refuse a valid time.
        if depart.tzinfo or depart < datetime.now() - timedelta(days=2):
            raise forms.ValidationError("The departure is in the past.")
        return depart

    def clean(self) -> dict:
        data = super().clean()
        ends = data.get("origin"), data.get("destination")
        if all(ends) and distance(*ends) < MIN_TRIP_MILES:
            raise forms.ValidationError("Origin and destination are the same place.")
        return data

    def trip(self) -> Trip:
        data = self.cleaned_data
        return Trip(
            origin=data["origin"],
            destination=data["destination"],
            depart=data["depart"],
            load_lb=data["load"],
            every=data["every"],
            rest_stops=data["rest"],
        )
