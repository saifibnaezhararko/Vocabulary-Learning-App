from django.conf import settings
from django.db import models


class GrammarTopic(models.Model):
    title = models.CharField(max_length=120)
    slug = models.SlugField(unique=True)
    order = models.PositiveIntegerField(default=1)
    lesson_markdown = models.TextField(help_text="Markdown content for grammar rules")
    exam_tags = models.JSONField(default=list, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["order"]

    def __str__(self):
        return self.title


class GrammarExercise(models.Model):
    DIFFICULTY_CHOICES = [
        ("easy", "Easy"),
        ("medium", "Medium"),
        ("hard", "Hard"),
    ]

    topic = models.ForeignKey(GrammarTopic, on_delete=models.CASCADE, related_name="exercises")
    prompt = models.TextField()
    options = models.JSONField(default=list)
    correct_answer = models.CharField(max_length=255)
    explanation = models.TextField(blank=True)
    difficulty = models.CharField(max_length=10, choices=DIFFICULTY_CHOICES, default="medium")

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.topic.title} — {self.prompt[:40]}"


class MockTest(models.Model):
    title = models.CharField(max_length=120)
    slug = models.SlugField(unique=True)
    exam_pattern = models.CharField(max_length=30, help_text="e.g. hsc, university_admission")
    duration_minutes = models.PositiveSmallIntegerField(default=30)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["title"]

    def __str__(self):
        return self.title


class MockTestQuestion(models.Model):
    mock_test = models.ForeignKey(MockTest, on_delete=models.CASCADE, related_name="mock_questions")
    exercise = models.ForeignKey(GrammarExercise, on_delete=models.CASCADE)
    order = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["order"]
        unique_together = [("mock_test", "order")]


class MockTestAttempt(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="mock_attempts"
    )
    mock_test = models.ForeignKey(MockTest, on_delete=models.CASCADE, related_name="attempts")
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    total_questions = models.PositiveSmallIntegerField(default=0)
    correct_answers = models.PositiveSmallIntegerField(default=0)
    score_percent = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.user} — {self.mock_test} ({self.score_percent}%)"


class MockTestAnswer(models.Model):
    attempt = models.ForeignKey(
        MockTestAttempt, on_delete=models.CASCADE, related_name="answers"
    )
    exercise = models.ForeignKey(GrammarExercise, on_delete=models.CASCADE)
    selected = models.CharField(max_length=255, blank=True)
    is_correct = models.BooleanField(default=False)
    order = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["order"]
        unique_together = [("attempt", "exercise")]

    def __str__(self):
        return f"{self.attempt_id} — Q{self.order}"
