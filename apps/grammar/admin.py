from django.contrib import admin

from .models import GrammarExercise, GrammarTopic, MockTest, MockTestQuestion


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
