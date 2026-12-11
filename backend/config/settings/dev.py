import os
import warnings

from django.core.management.utils import get_random_secret_key

from config.settings.base import *  # noqa: F403

DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
API_DOCS_ENABLED = os.environ.get("API_DOCS_ENABLED", "1") == "1"

if not ALLOWED_HOSTS:  # noqa: F405
    ALLOWED_HOSTS = ["localhost", "127.0.0.1"]

if not SECRET_KEY:  # noqa: F405
    SECRET_KEY = get_random_secret_key()
    warnings.warn(
        "DJANGO_SECRET_KEY is not set; using an ephemeral random key for this dev process.",
        RuntimeWarning,
        stacklevel=2,
    )

SIMPLE_JWT = {  # noqa: F405
    **SIMPLE_JWT,  # noqa: F405
    "SIGNING_KEY": JWT_SECRET or SECRET_KEY,  # noqa: F405
}

WHITENOISE_USE_FINDERS = True
STORAGES = {
    **STORAGES,  # noqa: F405
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}
