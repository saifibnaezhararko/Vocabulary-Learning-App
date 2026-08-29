"""Uploaded files kept in the database rather than on a disk."""

from django.db import models


class StoredFile(models.Model):
    """One uploaded file, bytes and all, living in the database.

    Container hosts hand a service a fresh filesystem on every deploy and, on
    the smaller plans, on every wake from idle — so anything written to disk at
    runtime is gone by morning. Uploads are small (avatars and screenshots are
    re-encoded and resized on the way in by ``apps.common.images``) and they are
    irreplaceable, which is exactly the trade that makes bytes-in-a-row the
    right call: they then persist, back up and restore with everything else.

    ``name`` is the storage key, so it carries the upload_to prefix that the
    field chose — "avatars/ab12….jpg", "screenshots/2026/08/….png".
    """

    name = models.CharField(max_length=255, unique=True)
    content = models.BinaryField()
    size = models.PositiveIntegerField(default=0)
    # Storage backends are asked for a modified time when a file is served
    # conditionally, and auto_now keeps that honest across overwrites.
    modified_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name
