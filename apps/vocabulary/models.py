from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


class PackCategory(models.TextChoices):
    BASIC = "basic", "Basic"
    MEDIUM = "medium", "Medium"
    HARD = "hard", "Hard"
    BBA_IBA = "bba_iba", "BBA / IBA Admission"
    SAT = "sat", "SAT"
    GRE = "gre", "GRE"
    IELTS = "ielts", "IELTS"


class PartOfSpeech(models.TextChoices):
    NOUN = "noun", "Noun"
    VERB = "verb", "Verb"
    ADJ = "adjective", "Adjective"
    ADV = "adverb", "Adverb"
    PREP = "preposition", "Preposition"
    OTHER = "other", "Other"


class SRSStatus(models.TextChoices):
    NEW = "new", "New"
    LEARNING = "learning", "Needs More Practice"
    REVIEW = "review", "Doing Well"
    MASTERED = "mastered", "Mastered"


class WordPack(models.Model):
    title = models.CharField(max_length=120)
    slug = models.SlugField(unique=True)
    category = models.CharField(max_length=20, choices=PackCategory.choices)
    order = models.PositiveIntegerField(default=1)
    description = models.TextField(blank=True)
    unlock_threshold = models.PositiveSmallIntegerField(
        default=60,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text="Minimum quiz score % to unlock next pack",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["category", "order"]
        unique_together = [("category", "order")]

    def __str__(self):
        return f"{self.get_category_display()} — Pack {self.order}"

    @property
    def word_count(self):
        return self.words.count()


class Word(models.Model):
    pack = models.ForeignKey(WordPack, on_delete=models.CASCADE, related_name="words")
    english = models.CharField(max_length=120)
    pronunciation = models.CharField(max_length=120, blank=True)
    english_meaning = models.TextField(blank=True, help_text="English definition")
    bengali_meaning = models.TextField()
    part_of_speech = models.CharField(max_length=20, choices=PartOfSpeech.choices)
    synonyms = models.JSONField(default=list, blank=True)
    antonyms = models.JSONField(default=list, blank=True)
    example_sentences = models.JSONField(default=list)
    audio_url = models.URLField(blank=True)
    order_in_pack = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["pack", "order_in_pack"]
        unique_together = [("pack", "english")]

    def __str__(self):
        return self.english


class Bookmark(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="bookmarks")
    word = models.ForeignKey(Word, on_delete=models.CASCADE, related_name="bookmarks")
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("user", "word")]
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user} — {self.word.english}"


class UserPackProgress(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="pack_progress"
    )
    pack = models.ForeignKey(WordPack, on_delete=models.CASCADE, related_name="user_progress")
    is_unlocked = models.BooleanField(default=False)
    best_score = models.PositiveSmallIntegerField(default=0)
    attempts = models.PositiveIntegerField(default=0)
    completed_at = models.DateTimeField(null=True, blank=True)
    last_attempt_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [("user", "pack")]
        verbose_name_plural = "User pack progress"

    def __str__(self):
        return f"{self.user} — {self.pack}"

    @property
    def is_passed(self):
        return self.best_score >= self.pack.unlock_threshold


class UserWordSRS(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="word_srs")
    word = models.ForeignKey(Word, on_delete=models.CASCADE, related_name="srs_records")
    status = models.CharField(max_length=20, choices=SRSStatus.choices, default=SRSStatus.NEW)
    ease_factor = models.FloatField(default=2.5)
    interval_index = models.PositiveSmallIntegerField(default=0)
    interval_days = models.PositiveSmallIntegerField(default=1)
    repetitions = models.PositiveIntegerField(default=0)
    correct_streak = models.PositiveIntegerField(default=0)
    incorrect_streak = models.PositiveIntegerField(default=0)
    total_reviews = models.PositiveIntegerField(default=0)
    total_correct = models.PositiveIntegerField(default=0)
    last_reviewed_at = models.DateTimeField(null=True, blank=True)
    next_review_at = models.DateTimeField(default=timezone.now)

    class Meta:
        unique_together = [("user", "word")]
        verbose_name = "User word SRS"
        verbose_name_plural = "User word SRS records"
        indexes = [
            models.Index(fields=["user", "next_review_at"]),
            models.Index(fields=["user", "status"]),
        ]

    def __str__(self):
        return f"{self.user} — {self.word.english} ({self.status})"

    @property
    def accuracy(self):
        if self.total_reviews == 0:
            return 0
        return round(100 * self.total_correct / self.total_reviews, 1)


class StudyDay(models.Model):
    """One row per user per calendar day — powers streaks and the heatmap."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="study_days"
    )
    date = models.DateField()
    reviews = models.PositiveIntegerField(default=0)
    correct = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = [("user", "date")]
        ordering = ["-date"]
        indexes = [models.Index(fields=["user", "date"])]

    def __str__(self):
        return f"{self.user} — {self.date} ({self.reviews} reviews)"

    @property
    def accuracy(self):
        if self.reviews == 0:
            return 0
        return round(100 * self.correct / self.reviews)
