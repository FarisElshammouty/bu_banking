"""
ChaseGuard - Intelligent Banking Platform
Django settings for extra_credit_union project.
"""
import os
from pathlib import Path
from datetime import timedelta

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = os.environ.get(
    'DJANGO_SECRET_KEY',
    'django-insecure-chaseguard-dev-key-change-in-production-2025'
)

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = os.environ.get('DJANGO_DEBUG', 'True').lower() in ('true', '1', 'yes')

ALLOWED_HOSTS = os.environ.get('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1,0.0.0.0').split(',')

# ──────────────────────────────────────────────
# Application definition
# ──────────────────────────────────────────────

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # Third-party
    'rest_framework',
    'rest_framework_simplejwt',
    # token_blacklist lets us invalidate a refresh token on logout or
    # password reset — without it, SimpleJWT's .blacklist() is a no-op
    # and a leaked refresh token stays valid until it naturally expires.
    'rest_framework_simplejwt.token_blacklist',
    'corsheaders',
    'django_filters',
    'drf_spectacular',

    # Local apps
    'accounts.apps.AccountsConfig',
    'banking.apps.BankingConfig',
    'fraud.apps.FraudConfig',
    'compliance.apps.ComplianceConfig',
    'analytics.apps.AnalyticsConfig',
    'notifications.apps.NotificationsConfig',
]

MIDDLEWARE = [
    # Run FIRST so every downstream layer (logging, audit, error handler)
    # sees a stable correlation ID.
    'compliance.request_id.RequestIDMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'compliance.security_headers.SecurityHeadersMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'compliance.middleware.AuditLogMiddleware',
]

# ──────────────────────────────────────────────
# Security defaults (tightened further in production)
# ──────────────────────────────────────────────
SECURE_HSTS_SECONDS = int(os.environ.get('SECURE_HSTS_SECONDS', '31536000'))
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SESSION_COOKIE_SECURE = not DEBUG
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = 'Lax'
X_FRAME_OPTIONS = 'DENY'

ROOT_URLCONF = 'extra_credit_union.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'extra_credit_union.wsgi.application'

# ──────────────────────────────────────────────
# Database - PostgreSQL via Docker
# ──────────────────────────────────────────────

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': os.environ.get('POSTGRES_DB', 'chaseguard'),
        'USER': os.environ.get('POSTGRES_USER', 'chaseguard_user'),
        'PASSWORD': os.environ.get('POSTGRES_PASSWORD', 'chaseguard_pass_2025'),
        'HOST': os.environ.get('POSTGRES_HOST', 'localhost'),
        'PORT': os.environ.get('POSTGRES_PORT', '5432'),
    }
}

# ──────────────────────────────────────────────
# Custom User Model
# ──────────────────────────────────────────────

AUTH_USER_MODEL = 'accounts.User'

# ──────────────────────────────────────────────
# Password validation
# ──────────────────────────────────────────────

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
     'OPTIONS': {'min_length': 10}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
    {'NAME': 'accounts.validators.ComplexPasswordValidator'},
]

# ──────────────────────────────────────────────
# Internationalization
# ──────────────────────────────────────────────

LANGUAGE_CODE = 'en-gb'
TIME_ZONE = 'Europe/London'
USE_I18N = True
USE_TZ = True

# ──────────────────────────────────────────────
# Static files (CSS, JavaScript, Images)
# ──────────────────────────────────────────────

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_DIRS = [BASE_DIR / 'static']

# ──────────────────────────────────────────────
# Default primary key field type
# ──────────────────────────────────────────────

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ──────────────────────────────────────────────
# Django REST Framework
# ──────────────────────────────────────────────

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework_simplejwt.authentication.JWTAuthentication',
        'rest_framework.authentication.SessionAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'DEFAULT_FILTER_BACKENDS': [
        'django_filters.rest_framework.DjangoFilterBackend',
        'rest_framework.filters.SearchFilter',
        'rest_framework.filters.OrderingFilter',
    ],
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 20,
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
    'DEFAULT_THROTTLE_CLASSES': [
        'rest_framework.throttling.AnonRateThrottle',
        'rest_framework.throttling.UserRateThrottle',
    ],
    'DEFAULT_THROTTLE_RATES': {
        'anon': '30/minute',
        'user': '120/minute',
        'login': '5/minute',
        'transfer': '20/minute',
        'register': '3/minute',
    },
}

# ──────────────────────────────────────────────
# SimpleJWT Configuration
# ──────────────────────────────────────────────

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=30),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=1),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
    'AUTH_HEADER_TYPES': ('Bearer',),
    'TOKEN_OBTAIN_SERIALIZER': 'accounts.serializers.CustomTokenObtainPairSerializer',
}

# ──────────────────────────────────────────────
# Refresh-token cookie configuration
# ──────────────────────────────────────────────
# We store the refresh token in an httpOnly cookie so XSS can't exfiltrate
# it. The access token stays in JS memory only (no localStorage). This
# means an attacker who manages to inject a script can only impersonate
# the user for the lifetime of the current access token (30 min) — they
# can't exfiltrate the refresh token to the attacker's machine.
REFRESH_COOKIE_NAME = 'cg_refresh'
# SameSite=Strict because the SPA and API live on the same site in
# production. In dev (localhost:3000 → localhost:8000) the browser still
# treats them as same-site so this works for local dev too.
REFRESH_COOKIE_SAMESITE = 'Lax' if DEBUG else 'Strict'
# Path-scoped to /api/v1/auth/ so the cookie isn't sent on every API
# call — only on auth-related ones (login, refresh, logout).
REFRESH_COOKIE_PATH = '/api/v1/auth/'
REFRESH_COOKIE_SECURE = not DEBUG  # Require HTTPS in production
REFRESH_COOKIE_MAX_AGE = int(SIMPLE_JWT['REFRESH_TOKEN_LIFETIME'].total_seconds())

# ──────────────────────────────────────────────
# drf-spectacular (Swagger/OpenAPI)
# ──────────────────────────────────────────────

SPECTACULAR_SETTINGS = {
    'TITLE': 'ChaseGuard API',
    'DESCRIPTION': 'Intelligent Banking Platform - JPMorgan Chase x Bournemouth University',
    'VERSION': '1.0.0',
    'SERVE_INCLUDE_SCHEMA': False,
    'SCHEMA_PATH_PREFIX': '/api/v1/',
    'COMPONENT_SPLIT_REQUEST': True,
    'TAGS': [
        {'name': 'Auth', 'description': 'Authentication, registration, and two-factor (TOTP) enrolment'},
        {'name': 'Users', 'description': 'User profile management'},
        {'name': 'Accounts', 'description': 'Bank account operations and PDF statements'},
        {'name': 'Transactions', 'description': 'Fund transfers and history'},
        {'name': 'Scheduled Payments', 'description': 'Recurring & one-off payments (Celery beat-driven)'},
        {'name': 'Beneficiaries', 'description': 'Transfer recipient management'},
        {'name': 'Notifications', 'description': 'In-app notification feed, mark-read, unread count'},
        {'name': 'Analytics', 'description': 'Budgets, savings goals, and financial wellness'},
        {'name': 'Audit', 'description': 'Audit log access (Compliance+)'},
        {'name': 'Fraud', 'description': 'Fraud detection and alert management (Compliance+)'},
    ],
}

# ──────────────────────────────────────────────
# CORS Configuration
# ──────────────────────────────────────────────

CORS_ALLOWED_ORIGINS = os.environ.get(
    'CORS_ALLOWED_ORIGINS',
    'http://localhost:3000,http://127.0.0.1:3000'
).split(',')

CORS_ALLOW_CREDENTIALS = True

# ──────────────────────────────────────────────
# Cache (Redis) — used for idempotency keys and any future short-lived
# per-request state. We use db 1 so Celery's broker on db 0 stays clean.
# Falls back to the in-memory backend if REDIS_URL is unreachable
# (handy in unit tests and when running outside Docker).
# ──────────────────────────────────────────────

CACHE_REDIS_URL = os.environ.get('CACHE_REDIS_URL', 'redis://localhost:6379/1')
CACHES = {
    'default': {
        'BACKEND': os.environ.get(
            'DJANGO_CACHE_BACKEND',
            'django.core.cache.backends.redis.RedisCache',
        ),
        'LOCATION': CACHE_REDIS_URL,
        'KEY_PREFIX': 'chaseguard',
        'TIMEOUT': 60 * 60,  # 1 hour default; per-call TTLs override.
    }
}

# ──────────────────────────────────────────────
# Celery Configuration (Redis broker)
# ──────────────────────────────────────────────

CELERY_BROKER_URL = os.environ.get('CELERY_BROKER_URL', 'redis://localhost:6379/0')
CELERY_RESULT_BACKEND = os.environ.get('CELERY_RESULT_BACKEND', 'redis://localhost:6379/0')
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE = TIME_ZONE

# ──────────────────────────────────────────────
# Email Configuration
# ──────────────────────────────────────────────
# In dev, messages print to the console (EMAIL_BACKEND below).
# In prod, set DJANGO_EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
# along with EMAIL_HOST, EMAIL_PORT, EMAIL_HOST_USER, EMAIL_HOST_PASSWORD,
# EMAIL_USE_TLS or EMAIL_USE_SSL.
EMAIL_BACKEND = os.environ.get(
    'DJANGO_EMAIL_BACKEND',
    'django.core.mail.backends.console.EmailBackend',
)
EMAIL_HOST = os.environ.get('EMAIL_HOST', 'localhost')
EMAIL_PORT = int(os.environ.get('EMAIL_PORT', '25'))
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
EMAIL_USE_TLS = os.environ.get('EMAIL_USE_TLS', 'False').lower() in ('true', '1', 'yes')
EMAIL_USE_SSL = os.environ.get('EMAIL_USE_SSL', 'False').lower() in ('true', '1', 'yes')
DEFAULT_FROM_EMAIL = os.environ.get(
    'DEFAULT_FROM_EMAIL', 'ChaseGuard Security <no-reply@chaseguard.co.uk>',
)
# When True, emails are dispatched inline (used in tests). When False the
# send is enqueued on the Celery worker so the request thread never blocks
# on SMTP.
NOTIFICATION_EMAIL_SYNC = os.environ.get(
    'NOTIFICATION_EMAIL_SYNC', 'True',
).lower() in ('true', '1', 'yes')

# ──────────────────────────────────────────────
# Fraud Detection Configuration
# ──────────────────────────────────────────────

FRAUD_FLAG_THRESHOLD = int(os.environ.get('FRAUD_FLAG_THRESHOLD', '50'))
FRAUD_ML_MODEL_PATH = BASE_DIR / 'fraud' / 'ml_models' / 'isolation_forest.joblib'

# ──────────────────────────────────────────────
# Logging
# ──────────────────────────────────────────────

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'filters': {
        'request_id': {
            '()': 'compliance.request_id.RequestIDFilter',
        },
    },
    'formatters': {
        'verbose': {
            # request_id lets on-call engineers join log lines to audit
            # rows and frontend error-boundary screenshots.
            'format': '{levelname} {asctime} rid={request_id} {module} {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'verbose',
            'filters': ['request_id'],
        },
    },
    'root': {
        'handlers': ['console'],
        'level': 'INFO',
    },
    'loggers': {
        'django': {
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        },
    },
}
