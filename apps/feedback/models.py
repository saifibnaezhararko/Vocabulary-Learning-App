"""User voice: feature requests people vote on, and private feedback to the team."""

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.common.storage import private_storage


class RequestStatus(models.TextChoices):
    OPEN = "open", "Open"
    PLANNED = "planned", "Planned"
    IN_PROGRESS = "in_progress", "In progress"
    SHIPPED = "shipped", "Shipped"
    DECLINED = "declined", "Not planned"


class RequestArea(models.TextChoices):
    VOCABULARY = "vocabulary", "Vocabulary & packs"
    REVIEW = "review", "Review & SRS"
    PRACTICE = "practice", "Practice modes"
    GRAMMAR = "grammar", "Grammar"
    QUIZ = "quiz", "Quizzes"
    UI = "ui", "Design & navigation"
    OTHER = "other", "Something else"


class FeedbackKind(models.TextChoices):
    BUG = "bug", "Something is broken"
    CONTENT = "content", "Wrong or missing content"
    IDEA = "idea", "General suggestion"
    PRAISE = "praise", "What I like"
    OTHER = "other", "Other"


class FeatureRequest(models.Model):
    """A public idea board — everyone sees every request and can upvote it."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="feature_requests",
    )
    title = models.CharField(max_length=120)
    description = models.TextField(max_length=2000)
    area = models.CharField(max_length=20, choices=RequestArea.choices, default=RequestArea.OTHER)
    status = models.CharField(max_length=15, choices=RequestStatus.choices, default=RequestStatus.OPEN)
    # Denormalised so the board can sort by popularity without a join.
    vote_count = models.PositiveIntegerField(default=0)
    admin_note = models.TextField(blank=True, help_text="Shown to users on the request")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-vote_count", "-created_at"]
        indexes = [models.Index(fields=["status", "-vote_count"])]

    def __str__(self):
        return self.title

    @property
    def is_closed(self) -> bool:
        return self.status in (RequestStatus.SHIPPED, RequestStatus.DECLINED)

    def recount_votes(self) -> int:
        self.vote_count = self.votes.count()
        self.save(update_fields=["vote_count"])
        return self.vote_count


class FeatureVote(models.Model):
    request = models.ForeignKey(FeatureRequest, on_delete=models.CASCADE, related_name="votes")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="feature_votes"
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        unique_together = [("request", "user")]

    def __str__(self):
        return f"{self.user} \u2191 {self.request}"


class Feedback(models.Model):
    """Private note to the team — only its author and staff ever read it."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="feedback_entries",
    )
    kind = models.CharField(max_length=10, choices=FeedbackKind.choices, default=FeedbackKind.IDEA)
    rating = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="1-5 stars, optional"
    )
    message = models.TextField(max_length=2000)
    # Kept on private storage and served only through feedback:screenshot — a
    # screenshot of a bug is also a screenshot of whatever else was on screen.
    screenshot = models.ImageField(
        upload_to="screenshots/%Y/%m/",
        storage=private_storage,
        blank=True,
        help_text="Optional screenshot, readable only by the author and staff",
    )
    page_url = models.CharField(max_length=300, blank=True, help_text="Page the user was on")
    reply = models.TextField(blank=True, help_text="Team reply, shown to the author")
    replied_at = models.DateTimeField(null=True, blank=True)
    is_resolved = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "feedback"

    def __str__(self):
        return f"{self.get_kind_display()} from {self.user}"
