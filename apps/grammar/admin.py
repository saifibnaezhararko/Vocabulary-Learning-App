from django.contrib import admin

from .models import (
    GrammarExercise,
    GrammarTopic,
    MockTest,
    MockTestAttempt,
    MockTestQuestion,
)


class GrammarExerciseInline(admin.TabularInline):
    model = GrammarExercise
    extra = 1


@admin.register(GrammarTopic)
class GrammarTopicAdmin(admin.ModelAdmin):
    list_display = ("title", "order", "is_active")
    prepopulated_fields = {"slug": ("title",)}
    inlines = [GrammarExerciseInline]


@admin.register(GrammarExercise)
class GrammarExerciseAdmin(admin.ModelAdmin):
    list_display = ("topic", "prompt", "difficulty")
    list_filter = ("difficulty", "topic")


class MockTestQuestionInline(admin.TabularInline):
    model = MockTestQuestion
    extra = 1


@admin.register(MockTest)
class MockTestAdmin(admin.ModelAdmin):
    list_display = ("title", "exam_pattern", "duration_minutes", "is_active")
    prepopulated_fields = {"slug": ("title",)}
    inlines = [MockTestQuestionInline]


@admin.register(MockTestAttempt)
class MockTestAttemptAdmin(admin.ModelAdmin):
    list_display = ("user", "mock_test", "score_percent", "correct_answers", "completed_at")
    list_filter = ("mock_test", "completed_at")
