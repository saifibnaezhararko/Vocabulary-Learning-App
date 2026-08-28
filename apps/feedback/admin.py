from django.contrib import admin
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html

from .models import Feedback, FeatureRequest, FeatureVote


@admin.register(FeatureRequest)
class FeatureRequestAdmin(admin.ModelAdmin):
    list_display = ("title", "user", "area", "status", "vote_count", "created_at")
    list_filter = ("status", "area", "created_at")
    list_editable = ("status",)
    search_fields = ("title", "description", "user__username")
    readonly_fields = ("vote_count", "created_at", "updated_at")
    actions = ["mark_planned", "mark_shipped", "recount_votes"]

    @admin.action(description="Mark selected requests as planned")
    def mark_planned(self, request, queryset):
        queryset.update(status="planned")

    @admin.action(description="Mark selected requests as shipped")
    def mark_shipped(self, request, queryset):
        queryset.update(status="shipped")

    @admin.action(description="Recount votes")
    def recount_votes(self, request, queryset):
        for feature in queryset:
            feature.recount_votes()


@admin.register(FeatureVote)
class FeatureVoteAdmin(admin.ModelAdmin):
    list_display = ("request", "user", "created_at")
    list_filter = ("created_at",)


@admin.register(Feedback)
class FeedbackAdmin(admin.ModelAdmin):
    list_display = (
        "user", "kind", "rating", "short_message", "has_screenshot", "is_resolved", "created_at"
    )
    list_filter = ("kind", "is_resolved", "rating", "created_at")
    search_fields = ("message", "user__username")
    readonly_fields = ("created_at", "page_url", "screenshot_preview")

    @admin.display(description="Message")
    def short_message(self, obj):
        return obj.message[:60]

    @admin.display(description="Shot", boolean=True)
    def has_screenshot(self, obj):
        return bool(obj.screenshot)

    @admin.display(description="Screenshot")
    def screenshot_preview(self, obj):
        """Served through the feedback view, which lets staff through."""
        if not obj.screenshot:
            return "—"
        url = reverse("feedback:feedback_screenshot", args=[obj.pk])
        return format_html(
            '<a href="{}" target="_blank" rel="noopener">'
            '<img src="{}" style="max-width:420px;height:auto;border-radius:6px;"></a>',
            url,
            url,
        )

    def save_model(self, request, obj, form, change):
        # Stamp the reply time the first time a reply is written.
        if obj.reply and not obj.replied_at:
            obj.replied_at = timezone.now()
        super().save_model(request, obj, form, change)
