from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from apps.common.storage import media_storage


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


class LearnStage(models.TextChoices):
    """Quizlet-style Learn Mode ladder: recognise it, then produce it."""

    RECOGNISE = "recognise", "Multiple choice"
    PRODUCE = "produce", "Type the answer"
    DONE = "done", "Learned"


class MeaningLanguage(models.TextChoices):
    """Which language a learner wants word meanings shown in."""

    BENGALI = "bn", "English → Bangla"
    ENGLISH = "en", "English → English"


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
    # Set only for a word a learner added themselves. is_public stays False
    # until staff review it, so it lives only in the owner's private pack and
    # never appears in search, quizzes, or anyone else's session.
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="added_words",
    )
    is_public = models.BooleanField(
        default=True,
        help_text="False while a user-submitted word awaits staff review",
    )

    class Meta:
        ordering = ["pack", "order_in_pack"]
        unique_together = [("pack", "english")]
        indexes = [models.Index(fields=["owner"])]

    def __str__(self):
        return self.english

    def meaning_for(self, lang: str) -> str:
        """The meaning in the learner's preferred language, falling back to the other."""
        if lang == MeaningLanguage.ENGLISH:
            return self.english_meaning or self.bengali_meaning
        return self.bengali_meaning or self.english_meaning

    def other_meaning_for(self, lang: str) -> str:
        """The meaning in the language opposite the preference — used as a hint."""
        if lang == MeaningLanguage.ENGLISH:
            return self.bengali_meaning
        return self.english_meaning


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
    learn_stage = models.CharField(
        max_length=20, choices=LearnStage.choices, default=LearnStage.RECOGNISE
    )
    ease_factor = models.FloatField(default=2.5)
    interval_index = models.PositiveSmallIntegerField(default=0)
    interval_days = models.PositiveSmallIntegerField(default=1)
    lapses = models.PositiveIntegerField(default=0)
    repetitions = models.PositiveIntegerField(default=0)
    correct_streak = models.PositiveIntegerField(default=0)
    incorrect_streak = models.PositiveIntegerField(default=0)
    total_reviews = models.PositiveIntegerField(default=0)
    total_correct = models.PositiveIntegerField(default=0)
    # Leitner box for the Magoosh-style flashcard decks: 0 = never flipped,
    # 5 = mastered. It runs alongside the SM-2 numbers above rather than
    # replacing them — the box answers "how far through this deck am I",
    # the interval answers "when should this word come back".
    box = models.PositiveSmallIntegerField(default=0)
    last_reviewed_at = models.DateTimeField(null=True, blank=True)
    next_review_at = models.DateTimeField(default=timezone.now)

    class Meta:
        unique_together = [("user", "word")]
        verbose_name = "User word SRS"
        verbose_name_plural = "User word SRS records"
        indexes = [
            models.Index(fields=["user", "next_review_at"]),
            models.Index(fields=["user", "status"]),
            models.Index(fields=["user", "box"]),
        ]

    def __str__(self):
        return f"{self.user} — {self.word.english} ({self.status})"

    @property
    def accuracy(self):
        if self.total_reviews == 0:
            return 0
        return round(100 * self.total_correct / self.total_reviews, 1)


class Mnemonic(models.Model):
    """A Memrise-style 'mem' — a memory hook someone invented for a word.

    Kept public by default so a good hook helps everyone, with an upvote
    count so the best ones float to the top of the word page.
    """

    word = models.ForeignKey(Word, on_delete=models.CASCADE, related_name="mnemonics")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="mnemonics"
    )
    text = models.TextField(max_length=400)
    is_public = models.BooleanField(default=True)
    votes = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-votes", "-created_at"]
        indexes = [models.Index(fields=["word", "-votes"])]

    def __str__(self):
        return f"{self.word.english}: {self.text[:40]}"


class MnemonicVote(models.Model):
    """One upvote per person per mem, so the counter can't be farmed."""

    mnemonic = models.ForeignKey(Mnemonic, on_delete=models.CASCADE, related_name="vote_records")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("mnemonic", "user")]


class CustomDeck(models.Model):
    """An Anki-style personal deck of self-authored cards."""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="decks"
    )
    title = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.owner} — {self.title}"

    @property
    def card_count(self):
        return self.cards.count()


class CustomCard(models.Model):
    deck = models.ForeignKey(CustomDeck, on_delete=models.CASCADE, related_name="cards")
    front = models.CharField(max_length=200)
    back = models.TextField(max_length=600)
    hint = models.CharField(max_length=200, blank=True)
    # Cards carry their own lightweight SRS state, mirroring UserWordSRS.
    ease_factor = models.FloatField(default=2.5)
    interval_days = models.PositiveSmallIntegerField(default=1)
    repetitions = models.PositiveIntegerField(default=0)
    lapses = models.PositiveIntegerField(default=0)
    next_review_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.front


class Achievement(models.Model):
    """A Duolingo-style badge. Rows are seeded, never user-created."""

    code = models.SlugField(unique=True)
    title = models.CharField(max_length=80)
    description = models.CharField(max_length=200)
    icon = models.CharField(max_length=8, default="🏅")
    tier = models.CharField(max_length=20, default="bronze")
    # Which counter to test, and the value that unlocks the badge.
    metric = models.CharField(max_length=30)
    threshold = models.PositiveIntegerField()
    order = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["order", "threshold"]

    def __str__(self):
        return self.title


class UserAchievement(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="achievements"
    )
    achievement = models.ForeignKey(Achievement, on_delete=models.CASCADE)
    earned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("user", "achievement")]
        ordering = ["-earned_at"]


class UserProfile(models.Model):
    """XP, level, goal state and public identity — the layer over the SRS."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile"
    )
    # Identity lives here rather than on User so a blank display name can fall
    # back to the username without touching auth.
    display_name = models.CharField(max_length=50, blank=True)
    avatar_emoji = models.CharField(max_length=8, default="🦉")
    # A photo wins over the emoji wherever an avatar is drawn; the emoji stays
    # as the fallback, so clearing the photo needs no other state.
    avatar_image = models.ImageField(
        upload_to="avatars/",
        storage=media_storage,
        blank=True,
        help_text="Optional photo, shown instead of the emoji avatar",
    )
    bio = models.CharField(max_length=400, blank=True)
    native_language = models.CharField(max_length=40, blank=True)
    xp = models.PositiveIntegerField(default=0)
    daily_goal = models.PositiveSmallIntegerField(default=20)
    streak_freezes = models.PositiveSmallIntegerField(default=2)
    last_goal_met_on = models.DateField(null=True, blank=True)
    total_rush_best = models.PositiveIntegerField(default=0)
    # Free text — feeds the personalised example generator.
    interests = models.CharField(
        max_length=300,
        blank=True,
        help_text="Comma-separated interests or profession, e.g. 'cardiology, football, macroeconomics'",
    )
    exam_date = models.DateField(
        null=True, blank=True, help_text="Target exam date, for the readiness forecast"
    )
    exam_name = models.CharField(max_length=40, blank=True)
    meaning_language = models.CharField(
        max_length=2,
        choices=MeaningLanguage.choices,
        default=MeaningLanguage.BENGALI,
        help_text="Which language word meanings are shown in across the app",
    )

    def __str__(self):
        return f"{self.user} — {self.xp} XP"

    @property
    def name(self) -> str:
        return self.display_name or self.user.get_username()

    @property
    def avatar_url(self) -> str:
        """URL of the uploaded photo, or "" when the emoji should be drawn."""
        if not self.avatar_image:
            return ""
        try:
            return self.avatar_image.url
        except ValueError:  # file recorded but storage can't build a URL
            return ""

    # Levels widen as you climb: 100 XP for L2, then progressively more.
    @property
    def level(self) -> int:
        level, needed = 1, 100
        remaining = self.xp
        while remaining >= needed:
            remaining -= needed
            level += 1
            needed = int(needed * 1.35)
        return level

    @property
    def level_progress(self) -> dict:
        level, needed = 1, 100
        remaining = self.xp
        while remaining >= needed:
            remaining -= needed
            level += 1
            needed = int(needed * 1.35)
        return {
            "level": level,
            "into": remaining,
            "needed": needed,
            "percent": round(100 * remaining / needed) if needed else 0,
        }


class GeneratedExample(models.Model):
    """Cache of Gemini-written, interest-tailored example sentences.

    Keyed by (word, interests) so two learners with the same stated interests
    share the cached generation instead of each paying for a call.
    """

    word = models.ForeignKey(Word, on_delete=models.CASCADE, related_name="generated_examples")
    interests_key = models.CharField(max_length=120, db_index=True)
    sentences = models.JSONField(default=list)
    hook = models.TextField(blank=True)
    source = models.CharField(max_length=20, default="gemini")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("word", "interests_key")]
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.word.english} for {self.interests_key}"


class WordImage(models.Model):
    """Cached Pexels photo for a word, powering Picture Vocab.

    Unlike GeneratedExample this is keyed by word alone — a photo isn't
    personalised, so every learner drilling this word shares one lookup.
    ``photo_url`` is blank when a search was already tried and came up empty,
    which is itself worth caching so a hard-to-photograph word (most C1/C2
    abstractions) isn't re-queried on every page load.
    """

    word = models.OneToOneField(Word, on_delete=models.CASCADE, related_name="image")
    photo_url = models.URLField(blank=True)
    # Pexels' own caption for the photo, shown under it as a hint. A photo of
    # an abstraction is ambiguous on its own ("which word does *this* show?"),
    # so the caption says what is in frame without naming the answer.
    caption = models.CharField(max_length=200, blank=True)
    # The photo is downloaded once into MEDIA_ROOT and served from there, so a
    # learner's browser never re-fetches it from Pexels. ``photo_url`` stays as
    # the record of where it came from (and as a fallback if the file is gone).
    image = models.ImageField(upload_to="word_images/", storage=media_storage, blank=True)
    photographer = models.CharField(max_length=120, blank=True)
    photographer_url = models.URLField(blank=True)
    pexels_url = models.URLField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.word.english} photo" if self.photo_url else f"{self.word.english} (no photo found)"

    @property
    def display_url(self) -> str:
        """The stored copy's URL, falling back to Pexels if it isn't saved."""
        if self.image:
            try:
                return self.image.url
            except ValueError:  # file recorded but storage can't build a URL
                pass
        return self.photo_url


class DebateSession(models.Model):
    """One run of the AI debate arena."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="debates"
    )
    topic = models.CharField(max_length=250)
    stance = models.CharField(max_length=250)
    target_words = models.ManyToManyField(Word, related_name="debates")
    transcript = models.JSONField(default=list)
    turns = models.PositiveSmallIntegerField(default=0)
    words_landed = models.PositiveSmallIntegerField(default=0)
    best_score = models.PositiveSmallIntegerField(default=0)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user} — {self.topic[:40]}"


class ReadingSession(models.Model):
    """A passage run through the ambient vocabulary replacer."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="readings"
    )
    title = models.CharField(max_length=200, blank=True)
    source_text = models.TextField()
    swap_rate = models.FloatField(default=0.05)
    swapped_words = models.ManyToManyField(Word, related_name="reading_sessions", blank=True)
    word_count = models.PositiveIntegerField(default=0)
    swap_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title or f"Reading {self.pk}"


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


class XPSource(models.TextChoices):
    REVIEW = "review", "Flashcard review"
    SESSION = "session", "Practice session"
    RUSH = "rush", "Word Rush"
    CARD = "card", "Custom deck card"
    DICTATION = "dictation", "Dictation"
    QUIZ = "quiz", "Quiz"
    GOAL = "goal", "Daily goal bonus"
    LEGACY = "legacy", "Earned before XP history was kept"
    OTHER = "other", "Other"


class XPEvent(models.Model):
    """Append-only ledger of every XP award.

    UserProfile.xp is a running total and can answer "how much XP does this
    person have" but never "how much did they earn last week" — which is the
    whole question a periodic leaderboard asks. Each award writes a row here so
    any time window can be summed after the fact.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="xp_events"
    )
    amount = models.IntegerField()
    source = models.CharField(max_length=20, choices=XPSource.choices, default=XPSource.OTHER)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            # The leaderboard filters on a window then groups by user; the
            # created_at-first index serves that, the pair serves "my history".
            models.Index(fields=["created_at"]),
            models.Index(fields=["user", "created_at"]),
        ]

    def __str__(self):
        return f"{self.user} +{self.amount} XP ({self.get_source_display()})"
