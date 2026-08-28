from django.contrib import admin

from .models import (
    Bookmark,
    StudyDay,
    UserPackProgress,
    UserWordSRS,
    Word,
    WordPack,
    XPEvent,
)


class WordInline(admin.TabularInline):
    model = Word
    extra = 0
    fields = ("english", "bengali_meaning", "part_of_speech", "order_in_pack")


@admin.register(WordPack)
class WordPackAdmin(admin.ModelAdmin):
    list_display = ("title", "category", "order", "unlock_threshold", "is_active")
    list_filter = ("category", "is_active")
    prepopulated_fields = {"slug": ("title",)}
    inlines = [WordInline]


@admin.action(description="Publish selected words to the shared dictionary")
def publish_words(modeladmin, request, queryset):
    updated = queryset.filter(is_public=False).update(is_public=True)
    modeladmin.message_user(request, f"Published {updated} word(s) to the shared dictionary.")


@admin.register(Word)
class WordAdmin(admin.ModelAdmin):
    list_display = ("english", "pack", "part_of_speech", "order_in_pack", "owner", "is_public")
    list_filter = ("pack__category", "part_of_speech", "is_public")
    search_fields = ("english", "bengali_meaning", "english_meaning", "owner__username")
    actions = [publish_words]
    fields = (
        "pack",
        "english",
        "pronunciation",
        "english_meaning",
        "bengali_meaning",
        "part_of_speech",
        "synonyms",
        "antonyms",
        "example_sentences",
        "audio_url",
        "order_in_pack",
        "owner",
        "is_public",
    )


@admin.register(Bookmark)
class BookmarkAdmin(admin.ModelAdmin):
    list_display = ("user", "word", "created_at")
    list_filter = ("created_at",)


@admin.register(UserPackProgress)
class UserPackProgressAdmin(admin.ModelAdmin):
    list_display = ("user", "pack", "is_unlocked", "best_score", "attempts", "completed_at")
    list_filter = ("is_unlocked", "pack__category")


@admin.register(UserWordSRS)
class UserWordSRSAdmin(admin.ModelAdmin):
    list_display = ("user", "word", "status", "interval_days", "correct_streak", "next_review_at")
    list_filter = ("status",)


@admin.register(StudyDay)
class StudyDayAdmin(admin.ModelAdmin):
    list_display = ("user", "date", "reviews", "correct", "accuracy")
    list_filter = ("date",)


@admin.register(XPEvent)
class XPEventAdmin(admin.ModelAdmin):
    list_display = ("user", "amount", "source", "created_at")
    list_filter = ("source", "created_at")
    search_fields = ("user__username",)
    date_hierarchy = "created_at"
