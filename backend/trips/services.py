"""One place for calls to other people's servers."""

import logging
from time import monotonic

import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

from .errors import TripError

logger = logging.getLogger(__name__)

# Opening a connection takes well under a second. If it doesn't open, trying again after a
# few seconds beats waiting as long as an answer may take.
CONNECT_SECONDS = 3.5
SLOW_SECONDS = 5  # worth a line in the log

# One session for all calls: connections stay open, which saves a handshake per question,
# and a connection that fails is tried again before anyone sees an error.
_session = requests.Session()
_session.headers["User-Agent"] = "weather-aware-truck-routing (demo)"
_session.mount(
    "https://",
    HTTPAdapter(pool_maxsize=16, max_retries=Retry(connect=2, read=0, backoff_factor=0.3)),
)


def fetch_json(name: str, url: str, *, params=None, body=None, timeout: float = 25) -> dict | list:
    """GET, or POST when there is a body. Raises TripError with a sentence for the user.

    `timeout` is how long the answer may take once the connection is open.
    """
    method = "GET" if body is None else "POST"
    limits = CONNECT_SECONDS, timeout
    started = monotonic()
    try:
        answer = _session.request(method, url, params=params, json=body, timeout=limits)
    except requests.RequestException as problem:
        raise TripError(f"The {name} service can't be reached right now.") from problem
    finally:
        seconds = monotonic() - started
        if seconds > SLOW_SECONDS:
            logger.warning("The %s service took %.1f seconds", name, seconds)
    if answer.status_code == 429:
        raise TripError(f"The free {name} service is busy. Please try again in a minute.")
    if not answer.ok:
        raise TripError(f"The {name} service couldn't answer this request.")
    return answer.json()
