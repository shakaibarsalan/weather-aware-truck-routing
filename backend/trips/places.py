"""Place search for the origin and destination fields."""

from django.core.cache import cache

from .services import fetch_json

URL = "https://photon.komoot.io/api/"
NORTH_AMERICA = "-168,14,-52,72"  # west, south, east, north
LAYERS = ("city", "district", "locality", "street", "house")


def search(text: str) -> list[dict]:
    """Up to five places that match, as {label, lat, lon}."""
    key = "places:" + "".join(c if c.isalnum() else "_" for c in text.lower())[:180]
    found = cache.get(key)
    if found is None:
        params = {"q": text, "limit": 8, "lang": "en", "bbox": NORTH_AMERICA, "layer": LAYERS}
        answer = fetch_json("place search", URL, params=params, timeout=8)
        by_label = {}
        for feature in answer["features"]:
            lon, lat = feature["geometry"]["coordinates"]
            by_label.setdefault(_label(feature["properties"]), (lat, lon))
        found = [{"label": k, "lat": lat, "lon": lon} for k, (lat, lon) in by_label.items()][:5]
        cache.set(key, found, 24 * 3600)
    return found


def _label(place: dict) -> str:
    street = " ".join(place[part] for part in ("housenumber", "street") if part in place)
    parts = [place.get("name"), street, place.get("city"), place.get("state")]
    if place.get("countrycode") != "US":
        parts.append(place.get("country"))
    return ", ".join(dict.fromkeys(part for part in parts if part))
