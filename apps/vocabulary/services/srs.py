"""Spaced repetition — a SuperMemo-2 scheduler, the algorithm Anki is built on.

SM-2 keeps a per-card *ease factor* and multiplies the interval by it on every
success, so easy words drift out to months while difficult ones stay in your
face. A lapse resets the interval and shaves the ease, which is what stops a
word you keep missing from disappearing for a month.
"""

from datetime import timedelta

from django.utils import timezone

from apps.vocabulary.models import LearnStage, SRSStatus

# First two successes use fixed steps; after that the ease factor takes over.
GRADUATING_INTERVAL = 1
EASY_INTERVAL = 4
SECOND_INTERVAL = 6
MIN_EASE = 1.3
MAX_INTERVAL_DAYS = 365

# Flashcard self-rating buttons map onto SM-2 quality scores.
RATING_QUALITY = {"again": 1, "hard": 3, "good": 4, "easy": 5}


def score_to_quality(is_correct: bool, response_time_sec: float | None = None) -> int:
    """Infer an SM-2 quality score when the user did not grade themselves."""
    if not is_correct:
        return 1
    if response_time_sec is None or response_time_sec <= 5:
        return 5
    if response_time_sec <= 12:
        return 4
    return 3


def derive_status(srs) -> str:
    if srs.repetitions >= 3 and srs.interval_days >= 21:
        return SRSStatus.MASTERED
    if srs.incorrect_streak >= 2 or (srs.total_reviews >= 3 and srs.accuracy < 50):
        return SRSStatus.LEARNING
    if srs.repetitions >= 1:
        return SRSStatus.REVIEW
    return SRSStatus.NEW


def _next_interval(srs, quality: int) -> int:
    """The SM-2 interval progression: 1 day, 6 days, then interval × ease."""
    if srs.repetitions == 0:
        return EASY_INTERVAL if quality == 5 else GRADUATING_INTERVAL
    if srs.repetitions == 1:
        return SECOND_INTERVAL
    return min(round(srs.interval_days * srs.ease_factor), MAX_INTERVAL_DAYS)


def update_srs(
    user_word_srs,
    is_correct: bool,
    response_time_sec: float | None = None,
    quality: int | None = None,
):
    srs = user_word_srs
    if quality is None:
        quality = score_to_quality(is_correct, response_time_sec)
    else:
        is_correct = quality >= 3

    srs.total_reviews += 1
    srs.last_reviewed_at = timezone.now()

    if is_correct:
        srs.total_correct += 1
        srs.correct_streak += 1
        srs.incorrect_streak = 0
        srs.interval_days = _next_interval(srs, quality)
        srs.repetitions += 1

        # The canonical SM-2 ease adjustment.
        srs.ease_factor = max(
            MIN_EASE,
            srs.ease_factor + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02)),
        )

        # Advance the Learn Mode ladder once recognition is reliable.
        if srs.learn_stage == LearnStage.RECOGNISE and srs.correct_streak >= 2:
            srs.learn_stage = LearnStage.PRODUCE
        elif srs.learn_stage == LearnStage.PRODUCE and srs.correct_streak >= 4:
            srs.learn_stage = LearnStage.DONE
    else:
        srs.incorrect_streak += 1
        srs.correct_streak = 0
        srs.repetitions = 0
        srs.lapses += 1
        srs.interval_days = GRADUATING_INTERVAL
        srs.ease_factor = max(MIN_EASE, srs.ease_factor - 0.2)
        # A miss drops you back down the ladder — you clearly can't produce it.
        if srs.learn_stage == LearnStage.DONE:
            srs.learn_stage = LearnStage.PRODUCE
        elif srs.learn_stage == LearnStage.PRODUCE:
            srs.learn_stage = LearnStage.RECOGNISE

    # interval_index is legacy but still surfaced in old templates; keep it sane.
    srs.interval_index = min(srs.repetitions, 3)
    srs.next_review_at = timezone.now() + timedelta(days=srs.interval_days)
    srs.status = derive_status(srs)
    return srs


def get_due_words(user, limit=20):
    from apps.vocabulary.models import UserWordSRS

    return (
        UserWordSRS.objects.filter(user=user, next_review_at__lte=timezone.now())
        .select_related("word", "word__pack")
        .order_by("next_review_at")[:limit]
    )


def dashboard_buckets(user):
    from apps.vocabulary.models import SRSStatus, UserWordSRS

    qs = UserWordSRS.objects.filter(user=user).select_related("word", "word__pack")
    return {
        "mastered": qs.filter(status=SRSStatus.MASTERED),
        "doing_well": qs.filter(status=SRSStatus.REVIEW),
        "needs_practice": qs.filter(status__in=[SRSStatus.NEW, SRSStatus.LEARNING]),
        "due_today": qs.filter(next_review_at__lte=timezone.now()).count(),
    }


def apply_quiz_results_to_srs(user, quiz_questions):
    from apps.vocabulary.models import UserWordSRS

    for question in quiz_questions:
        srs, _ = UserWordSRS.objects.get_or_create(user=user, word=question.word)
        update_srs(srs, is_correct=bool(question.is_correct))
        srs.save()


def apply_rating(user, word, rating: str):
    """Grade a flashcard from the Again/Hard/Good/Easy buttons."""
    from apps.vocabulary.models import UserWordSRS
    from apps.vocabulary.services.activity import record_activity
    from apps.vocabulary.models import XPSource
    from apps.vocabulary.services.gamification import (
        XP_CORRECT,
        XP_WRONG,
        award_xp,
        check_daily_goal,
        sync_achievements,
    )

    quality = RATING_QUALITY.get(rating)
    if quality is None:
        return None

    srs, _ = UserWordSRS.objects.get_or_create(user=user, word=word)
    update_srs(srs, is_correct=quality >= 3, quality=quality)
    srs.save()

    correct = quality >= 3
    record_activity(user, correct=correct)
    award_xp(user, XP_CORRECT if correct else XP_WRONG, XPSource.REVIEW)
    check_daily_goal(user)
    sync_achievements(user)
    return srs


def update_custom_card(card, rating: str):
    """The same SM-2 maths, applied to a user's own Anki-style card."""
    quality = RATING_QUALITY.get(rating)
    if quality is None:
        return card

    if quality >= 3:
        if card.repetitions == 0:
            card.interval_days = EASY_INTERVAL if quality == 5 else GRADUATING_INTERVAL
        elif card.repetitions == 1:
            card.interval_days = SECOND_INTERVAL
        else:
            card.interval_days = min(
                round(card.interval_days * card.ease_factor), MAX_INTERVAL_DAYS
            )
        card.repetitions += 1
        card.ease_factor = max(
            MIN_EASE,
            card.ease_factor + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02)),
        )
    else:
        card.repetitions = 0
        card.lapses += 1
        card.interval_days = GRADUATING_INTERVAL
        card.ease_factor = max(MIN_EASE, card.ease_factor - 0.2)

    card.next_review_at = timezone.now() + timedelta(days=card.interval_days)
    card.save()
    return card
