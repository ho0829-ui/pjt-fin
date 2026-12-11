import os
import uuid
import warnings

from django.core.management.utils import get_random_secret_key

from config.settings.base import *  # noqa: F403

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

SIMPLE_JWT = {  # noqa: F405
    **SIMPLE_JWT,  # noqa: F405
    "SIGNING_KEY": JWT_SECRET or SECRET_KEY,  # noqa: F405
}

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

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

# Isolate Redis keys per test run within the worktree's own slot DB.
REDIS_KEY_PREFIX = f"test:{WORKTREE_SLOT}:{uuid.uuid4().hex[:8]}:"  # noqa: F405

WHITENOISE_USE_FINDERS = True
STORAGES = {
    **STORAGES,  # noqa: F405
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}
