import os

from .base import *  # noqa: F403

DEBUG = False

# Render (and most PaaS hosts) terminate TLS at an edge proxy and forward the
# original scheme in this header. Without it Django reads every proxied request
# as plain http, and SECURE_SSL_REDIRECT below becomes an infinite redirect loop.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True

# Django checks the Origin header against this list on any POST made over https,
# so the login and quiz forms need the deployed domain to appear here.
CSRF_TRUSTED_ORIGINS = [
    o.strip()
    for o in os.getenv("DJANGO_CSRF_TRUSTED_ORIGINS", "https://*.onrender.com").split(",")
    if o.strip()
]
