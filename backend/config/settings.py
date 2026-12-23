"""Settings. The app keeps nothing between requests, so there is no database."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = Path(os.environ.get("FRONTEND_DIR", BASE_DIR.parent / "frontend" / "dist"))

DEBUG = os.environ.get("DEBUG", "0") == "1"
# Nothing is signed (no sessions, no logins), so a fixed fallback is harmless.
SECRET_KEY = os.environ.get("SECRET_KEY", "no-sessions-no-logins")
ALLOWED_HOSTS = os.environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")

INSTALLED_APPS = ["django.contrib.staticfiles", "trips"]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.middleware.gzip.GZipMiddleware",
    "django.middleware.common.CommonMiddleware",
]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
DATABASES = {}

# Answers from the routing and weather services are kept here. Set CACHE_DIR when the
# app runs in more than one process, so that they share what they already looked up.
CACHE_DIR = os.environ.get("CACHE_DIR")
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.filebased.FileBasedCache"
        if CACHE_DIR
        else "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": CACHE_DIR or "trips",
        "OPTIONS": {"MAX_ENTRIES": 20_000},
    }
}

STATIC_URL = "static/"
WHITENOISE_ROOT = FRONTEND_DIR if FRONTEND_DIR.is_dir() else None
WHITENOISE_INDEX_FILE = True

USE_TZ = True
TIME_ZONE = "UTC"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
