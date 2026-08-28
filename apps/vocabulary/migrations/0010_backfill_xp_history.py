"""Seed the XP ledger from the running totals that predate it.

Without this, every existing learner shows 0 on the all-time board while their
profile still reads thousands of XP. One "legacy" row per user reconciles the
two. It is dated to when they actually started — their first study day, else the
day they joined — so it lands in the past rather than inflating *today's* board.
"""

import datetime

from django.db import migrations
from django.utils import timezone


def backfill(apps, schema_editor):
    UserProfile = apps.get_model("vocabulary", "UserProfile")
    StudyDay = apps.get_model("vocabulary", "StudyDay")
    XPEvent = apps.get_model("vocabulary", "XPEvent")

    tz = timezone.get_current_timezone()
    rows = []
    for profile in UserProfile.objects.filter(xp__gt=0).select_related("user"):
        first_day = (
            StudyDay.objects.filter(user_id=profile.user_id).order_by("date").values_list("date", flat=True).first()
        )
        if first_day is not None:
            stamp = timezone.make_aware(
                datetime.datetime.combine(first_day, datetime.time(12, 0)), tz
            )
        else:
            stamp = profile.user.date_joined

        rows.append(
            XPEvent(
                user_id=profile.user_id,
                amount=profile.xp,
                source="legacy",
                created_at=stamp,
            )
        )

    XPEvent.objects.bulk_create(rows, batch_size=500)


def unbackfill(apps, schema_editor):
    apps.get_model("vocabulary", "XPEvent").objects.filter(source="legacy").delete()


class Migration(migrations.Migration):

    dependencies = [("vocabulary", "0009_xpevent")]

    operations = [migrations.RunPython(backfill, unbackfill)]
