"""Where user uploads are kept.

Two axes, deliberately kept apart. *Public vs private* is a permission
question: an avatar sits next to whatever you post on the idea board, a
feedback screenshot is a picture of whatever else was on your screen and is
only ever handed out by a view that checks who is asking. *Disk vs database*
is a durability question, answered by ``DB_BACKED_MEDIA`` — see
``DatabaseStorage`` for why a deployed instance wants the database.

Both callables are referenced by name from migrations rather than being
module-level instances, so switching either axis later is a settings change
and not a schema change.
"""

from urllib.parse import urljoin
from urllib.request import pathname2url

from django.conf import settings
from django.core.exceptions import SuspiciousFileOperation
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage, Storage
from django.utils.deconstruct import deconstructible


@deconstructible
class DatabaseStorage(Storage):
    """Keeps file bytes in ``StoredFile`` rows instead of on the filesystem.

    A container host replaces the filesystem on every deploy, and on free and
    small plans on every wake from idle, so an upload written to disk is
    guaranteed to be lost — usually quietly, some weeks later. The database is
    the one thing on such a host that is actually persistent and actually
    backed up, and these files are small enough (capped at
    ``DB_BACKED_MEDIA_MAX_BYTES``, and already resized before they arrive) that
    storing them as rows costs little and buys never losing them.

    ``base_url`` of ``None`` means the file has no public URL at all, which is
    what the private half wants: ``url()`` then raises, exactly as Django's own
    ``FileSystemStorage`` does without a base URL, so a template that reaches
    for a screenshot URL fails loudly rather than leaking one.
    """

    def __init__(self, base_url=None):
        self.base_url = base_url

    def __eq__(self, other):
        return isinstance(other, DatabaseStorage) and self.base_url == other.base_url

    def _row(self, name):
        from apps.common.models import StoredFile

        return StoredFile.objects.filter(name=name)

    def _open(self, name, mode="rb"):
        from apps.common.models import StoredFile

        try:
            row = StoredFile.objects.get(name=name)
        except StoredFile.DoesNotExist as exc:
            raise FileNotFoundError(name) from exc
        return ContentFile(bytes(row.content), name=name)

    def _save(self, name, content):
        from apps.common.models import StoredFile

        content.seek(0)
        data = content.read()
        limit = settings.DB_BACKED_MEDIA_MAX_BYTES
        if len(data) > limit:
            raise SuspiciousFileOperation(
                f"Upload is {len(data)} bytes, over the {limit} byte limit for database storage."
            )
        StoredFile.objects.update_or_create(
            name=name, defaults={"content": data, "size": len(data)}
        )
        return name

    def exists(self, name):
        return self._row(name).exists()

    def delete(self, name):
        self._row(name).delete()

    def size(self, name):
        size = self._row(name).values_list("size", flat=True).first()
        if size is None:
            raise FileNotFoundError(name)
        return size

    def get_modified_time(self, name):
        stamp = self._row(name).values_list("modified_at", flat=True).first()
        if stamp is None:
            raise FileNotFoundError(name)
        return stamp

    def get_created_time(self, name):
        stamp = self._row(name).values_list("created_at", flat=True).first()
        if stamp is None:
            raise FileNotFoundError(name)
        return stamp

    def listdir(self, path):
        prefix = path.rstrip("/") + "/" if path else ""
        names = self._row_names(prefix)
        directories, files = set(), []
        for name in names:
            rest = name[len(prefix) :]
            head, sep, _ = rest.partition("/")
            if sep:
                directories.add(head)
            else:
                files.append(rest)
        return sorted(directories), sorted(files)

    def _row_names(self, prefix):
        from apps.common.models import StoredFile

        return StoredFile.objects.filter(name__startswith=prefix).values_list("name", flat=True)

    def url(self, name):
        if self.base_url is None:
            raise ValueError("This file is not served from a public URL.")
        return urljoin(self.base_url, pathname2url(name))


def media_storage():
    """Public uploads — profile photos, and the cached Picture Vocab shots."""
    if settings.DB_BACKED_MEDIA:
        return DatabaseStorage(base_url=settings.MEDIA_URL)
    return FileSystemStorage(location=settings.MEDIA_ROOT, base_url=settings.MEDIA_URL)


def private_storage():
    """Files kept off any public URL, handed out only by a view that checks.

    A callable rather than a module-level instance: Django records the
    reference in the migration, so moving PRIVATE_MEDIA_ROOT later is a
    settings change and not a schema change.
    """
    if settings.DB_BACKED_MEDIA:
        return DatabaseStorage()
    return FileSystemStorage(location=settings.PRIVATE_MEDIA_ROOT)
