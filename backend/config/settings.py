import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def _load_dotenv(env_path: Path) -> None:
    """Load key=value pairs from .env without overriding existing environment variables."""
    if not env_path.is_file():
        return
    with env_path.open('r', encoding='utf-8') as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, val = line.split('=', 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key:
                os.environ.setdefault(key, val)


_load_dotenv(BASE_DIR / '.env')

SECRET_KEY = os.environ.get('SECRET_KEY', 'masar-in-prod-traceability-secret-key-2026-dev-only')

DEBUG = os.environ.get('DEBUG', 'True').lower() in ('true', '1', 'yes')
IS_TESTING = 'test' in sys.argv

ALLOWED_HOSTS = [
    h.strip() for h in os.environ.get('ALLOWED_HOSTS', '*' if DEBUG else 'localhost,127.0.0.1').split(',') if h.strip()
]

DATA_DIR = os.environ.get('DATA_DIR', os.path.join(BASE_DIR, 'data'))
os.makedirs(DATA_DIR, exist_ok=True)
LOG_DIR = os.environ.get('LOG_DIR', os.path.join(DATA_DIR, 'logs'))
os.makedirs(LOG_DIR, exist_ok=True)

# Ensure default SQLite database is copied to data directory if not present
from backend.masar_core.managers.database_manager import DatabaseManager
DatabaseManager.ensure_default_database(data_dir=DATA_DIR, base_dir=BASE_DIR)

INSTALLED_APPS = [
    'django.contrib.contenttypes',

    # Third-party apps
    'corsheaders',
    'rest_framework',

    # Masar Core Apps
    'backend.apps.identity',
    'backend.apps.stock',
    'backend.apps.production',
    'backend.apps.procurement',
    'backend.apps.customization',
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'backend.config.middleware.PuDatabaseContextMiddleware',
    'backend.config.middleware.MasarAuthMiddleware',
]

ROOT_URLCONF = 'backend.config.urls'

WSGI_APPLICATION = 'backend.config.wsgi.application'

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': os.path.join(DATA_DIR, 'masar.db'),
        'OPTIONS': {
            'timeout': 20,
        },
    }
}

DATABASE_ROUTERS = ['backend.config.db_router.PuDatabaseRouter']

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# REST Framework Configuration
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'backend.config.permissions.MasarRequestAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'backend.config.permissions.IsMasarAuthenticated',
    ],
    'DEFAULT_RENDERER_CLASSES': [
        'rest_framework.renderers.JSONRenderer',
    ],
    'DEFAULT_PARSER_CLASSES': [
        'rest_framework.parsers.JSONParser',
        'rest_framework.parsers.FormParser',
        'rest_framework.parsers.MultiPartParser',
    ],
    'UNAUTHENTICATED_USER': None,
}

# CORS Configuration
_cors_origins_env = [
    o.strip() for o in os.environ.get('CORS_ALLOWED_ORIGINS', '').split(',') if o.strip()
]
if _cors_origins_env:
    CORS_ALLOW_ALL_ORIGINS = False
    CORS_ALLOWED_ORIGINS = _cors_origins_env
else:
    CORS_ALLOW_ALL_ORIGINS = DEBUG
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_HEADERS = [
    'accept',
    'accept-encoding',
    'authorization',
    'content-type',
    'dnt',
    'origin',
    'user-agent',
    'x-csrftoken',
    'x-requested-with',
    'x-bypass-token',
    'x-request-id',
]
CORS_EXPOSE_HEADERS = [
    'x-auth-mode',
    'x-request-id',
]

# Security & HTTPS Hardening (automatically enforced when DEBUG=False)
X_FRAME_OPTIONS = 'DENY'
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SECURE_SSL_REDIRECT = os.environ.get(
    'SECURE_SSL_REDIRECT', 'false' if (DEBUG or IS_TESTING) else 'true'
).lower() in ('true', '1', 'yes')
SECURE_HSTS_SECONDS = int(os.environ.get('SECURE_HSTS_SECONDS', '0' if DEBUG else '31536000'))
SECURE_HSTS_INCLUDE_SUBDOMAINS = not DEBUG
SECURE_HSTS_PRELOAD = os.environ.get(
    'SECURE_HSTS_PRELOAD', 'false' if DEBUG else 'true'
).lower() in ('true', '1', 'yes')
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG

# Auth & Token Lifecycle
AUTH_BYPASS_MASTER_TOKEN = os.environ.get('AUTH_BYPASS_MASTER_TOKEN', 'masar-dev-bypass-secret-token-2026')
_default_bypass = 'true' if (DEBUG or IS_TESTING) else 'false'
AUTH_BYPASS_ENABLED = os.environ.get('AUTH_BYPASS_ENABLED', _default_bypass).lower() in ('true', '1', 'yes')
API_TOKEN_TTL_HOURS = int(os.environ.get('API_TOKEN_TTL_HOURS', '168'))  # 7 days default

# Structured Logging
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'standard': {
            'format': '%(asctime)s [%(levelname)s] %(name)s: %(message)s',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'standard',
        },
        'file': {
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': os.path.join(LOG_DIR, 'masar.log'),
            'maxBytes': 5 * 1024 * 1024,
            'backupCount': 5,
            'formatter': 'standard',
        },
    },
    'root': {
        'handlers': ['console'] if IS_TESTING else ['console', 'file'],
        'level': os.environ.get('LOG_LEVEL', 'INFO'),
    },
}
