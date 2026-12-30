import os
from pathlib import Path
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured

from .deployment import cookie_scope, data_directory, parse_origin, parse_port, signing_key


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = data_directory(BASE_DIR)
PUBLIC_ORIGIN = parse_origin(os.environ.get("HIVE_PUBLIC_ORIGIN", ""))
PORT = parse_port(os.environ.get("HIVE_PORT", "4190"))
SECRET_KEY = signing_key(DATA_DIR, bool(PUBLIC_ORIGIN))
DEBUG = False
SPARK_OPERATOR_REVIEW = os.environ.get("SPARK_OPERATOR_REVIEW") == "1"
ALLOWED_HOSTS = [urlsplit(PUBLIC_ORIGIN).hostname] if PUBLIC_ORIGIN else ["localhost", "127.0.0.1", "[::1]"]
INTERFACE = os.environ.get("SPARK_INTERFACE", "web")
if INTERFACE not in {"web", "data"}:
    raise ImproperlyConfigured("Set SPARK_INTERFACE to web or data.")
ROOT_URLCONF = "hiveapp.data_urls" if INTERFACE == "data" else "hiveapp.urls"
INSTALLED_APPS = ["django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions", "hiveapp"]
MIDDLEWARE = [
    "hiveapp.deployment.ProxyAuthority",
    "django.middleware.security.SecurityMiddleware",
    "hiveapp.middleware.ResponsePolicy",
    "django.middleware.common.CommonMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request", "django.contrib.auth.context_processors.auth",
    ]},
}]
DATABASES = {"default": {
    "ENGINE": "django.db.backends.sqlite3",
    "NAME": DATA_DIR / "hive.sqlite3",
    "OPTIONS": {"timeout": 12, "transaction_mode": "IMMEDIATE"},
}}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
TIME_ZONE = "UTC"
LOGIN_URL = "/login/"
LOGIN_REDIRECT_URL = "/"
COOKIE_SCOPE = cookie_scope(DATA_DIR, PORT, PUBLIC_ORIGIN)
SESSION_COOKIE_NAME = COOKIE_SCOPE + "_session"
CSRF_COOKIE_NAME = COOKIE_SCOPE + "_csrf"
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
SESSION_COOKIE_AGE = 14 * 86400
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = SECURE_SSL_REDIRECT = bool(PUBLIC_ORIGIN)
SECURE_HSTS_SECONDS = 31536000 if PUBLIC_ORIGIN else 0
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
DATA_UPLOAD_MAX_MEMORY_SIZE = 96 * 1024
DATA_UPLOAD_MAX_NUMBER_FILES = 1
DATA_UPLOAD_MAX_NUMBER_FIELDS = 180
FILE_UPLOAD_TEMP_DIR = DATA_DIR
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
