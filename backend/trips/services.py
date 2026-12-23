"""One place for calls to other people's servers."""

import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

from .errors import TripError

# One session for all calls: connections stay open, which saves a handshake per question,
# and a connection that fails is tried again before anyone sees an error.
_session = requests.Session()
_session.headers["User-Agent"] = "weather-aware-truck-routing (demo)"
_session.mount(
    "https://",
    HTTPAdapter(pool_maxsize=16, max_retries=Retry(connect=3, read=0, backoff_factor=0.3)),
)


def fetch_json(name: str, url: str, *, params=None, body=None, timeout: float = 25) -> dict | list:
    """GET, or POST when there is a body. Raises TripError with a sentence for the user."""
    try:
        if body is None:
            answer = _session.get(url, params=params, timeout=timeout)
        else:
            answer = _session.post(url, json=body, timeout=timeout)
    except requests.RequestException as problem:
        raise TripError(f"The {name} service can't be reached right now.") from problem
    if answer.status_code == 429:
        raise TripError(f"The free {name} service is busy. Please try again in a minute.")
    if not answer.ok:
        raise TripError(f"The {name} service couldn't answer this request.")
    return answer.json()
