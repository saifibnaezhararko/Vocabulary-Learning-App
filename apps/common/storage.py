"""Storage for uploads that must not be reachable at a public URL."""

from django.conf import settings
from django.core.files.storage import FileSystemStorage


def private_storage() -> FileSystemStorage:
    """Files kept outside MEDIA_ROOT, so no static handler can serve them.

    A callable rather than a module-level instance: Django records the
    reference in the migration, so moving PRIVATE_MEDIA_ROOT later is a
    settings change and not a schema change.
    """
    return FileSystemStorage(location=settings.PRIVATE_MEDIA_ROOT)
