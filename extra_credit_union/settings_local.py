"""
Local development settings — uses SQLite when PostgreSQL is not available.
"""
from .settings import *  # noqa: F401, F403

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

# Allow all localhost origins in local dev
CORS_ALLOW_ALL_ORIGINS = True

# Tests use pytest-django's locmem email backend via the `mailoutbox`
# fixture, but we set it here too so dev-server requests don't try to
# talk to a real SMTP server.
EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
NOTIFICATION_EMAIL_SYNC = True

# Tests must not depend on Redis being up. The locmem backend is
# per-process but shared across requests within a single test, which is
# the only thing the idempotency key flow actually needs.
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'chaseguard-test',
    }
}

# Run Celery tasks inline (no broker) during tests & local dev. In
# production the real broker runs; here we want export jobs to complete
# synchronously so pytest can assert on their output.
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
