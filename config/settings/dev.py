from .base import *  # noqa: F403

DEBUG = True

# Plain static storage locally. The hashed manifest backend in base.py needs a
# collectstatic run before it can resolve a {% static %} tag, which breaks the
# test suite — tests always render with DEBUG off.
STORAGES = {
    **STORAGES,  # noqa: F405
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
