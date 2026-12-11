import os
import warnings

from django.core.management.utils import get_random_secret_key

from config.settings.base import *  # noqa: F403
from config.settings.base import _replace_redis_db

DEBUG = False
API_DOCS_ENABLED = os.environ.get("API_DOCS_ENABLED", "1") == "1"

if not ALLOWED_HOSTS:  # noqa: F405
    ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]

if not SECRET_KEY:  # noqa: F405
    SECRET_KEY = get_random_secret_key()
    warnings.warn(
        "DJANGO_SECRET_KEY is not set; using an ephemeral random key for this test process.",
        RuntimeWarning,
        stacklevel=2,
    )

DATABASES["default"]["CONN_MAX_AGE"] = 0  # noqa: F405

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
    }
}

CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels.layers.InMemoryChannelLayer",
    }
}

CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True

_slot_raw = os.environ.get("WORKTREE_SLOT", "0").strip()
try:
    _slot = int(_slot_raw)
except ValueError:
    _slot = 0

REDIS_TEST_URL = (
    os.environ.get("REDIS_TEST_URL", "").strip() or _replace_redis_db(REDIS_URL, 10 + (_slot % 6))  # noqa: F405
)
REDIS_HEALTH_URL = REDIS_TEST_URL
