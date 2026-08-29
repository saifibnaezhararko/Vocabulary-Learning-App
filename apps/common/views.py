"""Serving for uploads that live in the database."""

import mimetypes

from django.core.files.storage import default_storage
from django.http import FileResponse, Http404
from django.views.decorators.cache import cache_control

from apps.common.storage import media_storage


@cache_control(max_age=60 * 60 * 24 * 30, public=True, immutable=True)
def stored_media(request, name):
    """Hand back a public upload — an avatar, or a cached Picture Vocab shot.

    Only reachable when uploads are database-backed; otherwise the files are on
    disk and a real static handler serves them. Names are content-addressed or
    uuid-based, never reused for different bytes, so this can be cached hard.

    Nothing here is private: the feedback screenshots that *are* private use a
    storage with no public URL at all and are served by feedback:screenshot,
    which checks who is asking first.
    """
    storage = media_storage()
    if not storage.exists(name):
        raise Http404("No such file")
    content_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
    return FileResponse(storage.open(name, "rb"), content_type=content_type)
