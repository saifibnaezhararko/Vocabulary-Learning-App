from django.contrib import admin

from .models import QuizQuestion, QuizSession


class QuizQuestionInline(admin.TabularInline):
    model = QuizQuestion
    extra = 0
    readonly_fields = ("prompt", "correct_answer", "user_answer", "is_correct")


@admin.register(QuizSession)
class QuizSessionAdmin(admin.ModelAdmin):
    list_display = ("user", "pack", "quiz_type", "score_percent", "passed", "completed_at")
    list_filter = ("quiz_type", "passed")
    inlines = [QuizQuestionInline]


@admin.register(QuizQuestion)
class QuizQuestionAdmin(admin.ModelAdmin):
    list_display = ("session", "word", "question_type", "is_correct")
    list_filter = ("question_type", "is_correct")
