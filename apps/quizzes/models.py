from django.conf import settings
from django.db import models


class QuizType(models.TextChoices):
    ACTIVE_RECALL = "active_recall", "Word ↔ Meaning Match"
    CONTEXTUAL = "contextual", "Fill in the Blank"
    SYNONYM = "synonym", "Synonym MCQ"
    ANTONYM = "antonym", "Antonym MCQ"


class QuizSession(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="quiz_sessions")
    pack = models.ForeignKey("vocabulary.WordPack", on_delete=models.CASCADE, related_name="quiz_sessions")
    quiz_type = models.CharField(max_length=20, choices=QuizType.choices, default=QuizType.ACTIVE_RECALL)
    score_percent = models.PositiveSmallIntegerField(default=0)
    total_questions = models.PositiveSmallIntegerField(default=0)
    correct_answers = models.PositiveSmallIntegerField(default=0)
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    passed = models.BooleanField(default=False)

    class Meta:
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.user} — {self.pack} ({self.quiz_type})"


class QuizQuestion(models.Model):
    session = models.ForeignKey(QuizSession, on_delete=models.CASCADE, related_name="questions")
    word = models.ForeignKey("vocabulary.Word", on_delete=models.CASCADE)
    question_type = models.CharField(max_length=20, choices=QuizType.choices)
    prompt = models.TextField()
    options = models.JSONField(default=list, blank=True)
    correct_answer = models.CharField(max_length=255)
    explanation = models.TextField(blank=True)
    user_answer = models.CharField(max_length=255, blank=True)
    is_correct = models.BooleanField(null=True, blank=True)
    answered_at = models.DateTimeField(null=True, blank=True)
    order = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["order"]

    def __str__(self):
        return f"Q{self.order}: {self.word.english}"
