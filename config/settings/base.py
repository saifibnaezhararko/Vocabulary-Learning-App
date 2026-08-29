import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent.parent

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "django-insecure-dev-key-change-in-production")

DEBUG = os.getenv("DJANGO_DEBUG", "True").lower() in ("true", "1", "yes")

ALLOWED_HOSTS = [
    h.strip()
    for h in os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if h.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django_htmx",
    "apps.common",
    "apps.accounts",
    "apps.vocabulary",
    "apps.quizzes",
    "apps.grammar",
    "apps.feedback",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.vocabulary.context_processors.nav_state",
            ],
            "builtins": ["apps.vocabulary.templatetags.vocab_extras"],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# A single DATABASE_URL wins when it is set. Managed-Postgres hosts inject it
# for you when a database is attached, and letting it win means a deploy can
# never end up quietly on a throwaway SQLite file because one of six separate
# DB_* variables was missed. Without it we fall back to those variables, so
# local work and the documented Postgres setup in .env.example are unchanged.
_DATABASE_URL = os.getenv("DATABASE_URL", "")
if _DATABASE_URL:
    import dj_database_url

    DATABASES = {
        "default": dj_database_url.parse(
            _DATABASE_URL,
            # Reuse connections between requests, and check one is still alive
            # before handing it out — a managed database that idles out its
            # side of the socket otherwise surfaces as a random 500.
            conn_max_age=600,
            conn_health_checks=True,
        )
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": os.getenv("DB_ENGINE", "django.db.backends.sqlite3"),
            "NAME": os.getenv("DB_NAME", str(BASE_DIR / "db.sqlite3")),
            "USER": os.getenv("DB_USER", ""),
            "PASSWORD": os.getenv("DB_PASSWORD", ""),
            "HOST": os.getenv("DB_HOST", ""),
            "PORT": os.getenv("DB_PORT", ""),
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Dhaka"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# User uploads. Profile photos are public — they sit beside anything you post
# on the idea board. Feedback screenshots are not: they live outside MEDIA_ROOT
# and are only ever handed out by a view that checks who is asking.
MEDIA_URL = "/media/"
MEDIA_ROOT = Path(os.getenv("DJANGO_MEDIA_ROOT", str(BASE_DIR / "media")))
PRIVATE_MEDIA_ROOT = Path(os.getenv("DJANGO_PRIVATE_MEDIA_ROOT", str(BASE_DIR / "private-media")))

# Uploads in the database instead of on disk. Off locally, where a real
# directory is easier to poke at; on wherever the filesystem is thrown away
# between deploys, which on a container host is the normal case and would
# otherwise take every profile photo and feedback screenshot with it.
DB_BACKED_MEDIA = os.getenv("DJANGO_DB_BACKED_MEDIA", "False").lower() in ("true", "1", "yes")
# Uploads are re-encoded and shrunk before they are stored, so this is a
# backstop against a pathological file rather than the usual limit.
DB_BACKED_MEDIA_MAX_BYTES = int(os.getenv("DJANGO_DB_BACKED_MEDIA_MAX_BYTES", 8 * 1024 * 1024))

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "vocabulary:dashboard"
LOGOUT_REDIRECT_URL = "accounts:login"
