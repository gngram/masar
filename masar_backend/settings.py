import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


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

SECRET_KEY = os.environ.get('SECRET_KEY', 'masar-in-prod-traceability-secret-key-2026-tii')

DEBUG = os.environ.get('DEBUG', 'True').lower() in ('true', '1', 'yes')

ALLOWED_HOSTS = [
    h.strip() for h in os.environ.get('ALLOWED_HOSTS', '*').split(',') if h.strip()
]

DATA_DIR = os.environ.get('DATA_DIR', os.path.join(BASE_DIR, 'data'))
os.makedirs(DATA_DIR, exist_ok=True)

# Ensure default SQLite database is copied to data directory if not present
default_db_source = os.path.join(BASE_DIR, 'customization', 'defaults', 'masar_default.db')
target_db_path = os.path.join(DATA_DIR, 'masar.db')
if not os.path.exists(target_db_path) and os.path.exists(default_db_source):
    import shutil
    shutil.copyfile(default_db_source, target_db_path)

INSTALLED_APPS = [
    'django.contrib.contenttypes',
    
    # Third-party apps
    'corsheaders',
    'rest_framework',

    # Masar Core Apps
    'identity',
    'part',
    'stock',
    'production',
    'procurement',
    'customization',
    'cards',
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.middleware.common.CommonMiddleware',
    'masar_backend.middleware.MasarAuthMiddleware',
]

ROOT_URLCONF = 'masar_backend.urls'


WSGI_APPLICATION = 'masar_backend.wsgi.application'

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': os.path.join(DATA_DIR, 'masar.db'),
    }
}

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True


DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# REST Framework Configuration
REST_FRAMEWORK = {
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
CORS_ALLOW_ALL_ORIGINS = True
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

AUTH_BYPASS_MASTER_TOKEN = os.environ.get('AUTH_BYPASS_MASTER_TOKEN', 'masar-dev-bypass-secret-token-2026')
AUTH_BYPASS_ENABLED = os.environ.get('AUTH_BYPASS_ENABLED', 'true').lower() in ('true', '1', 'yes')
