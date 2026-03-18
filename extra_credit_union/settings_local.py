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
