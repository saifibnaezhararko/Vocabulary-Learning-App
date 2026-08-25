from datetime import timedelta

from django.utils import timezone

from apps.vocabulary.models import SRSStatus

INTERVALS = [1, 3, 7, 30]


def score_to_quality(is_correct: bool, response_time_sec: float | None = None) -> int:
    if not is_correct:
        return 1
    if response_time_sec is None or response_time_sec <= 5:
        return 5
    if response_time_sec <= 12:
        return 4
    return 3


def derive_status(srs) -> str:
    if srs.repetitions >= 4 and srs.correct_streak >= 3 and srs.interval_index >= 3:
        return SRSStatus.MASTERED
    if srs.incorrect_streak >= 2 or srs.accuracy < 50:
        return SRSStatus.LEARNING
    if srs.repetitions >= 1:
        return SRSStatus.REVIEW
    return SRSStatus.NEW


def update_srs(user_word_srs, is_correct: bool, response_time_sec: float | None = None):
    srs = user_word_srs
    quality = score_to_quality(is_correct, response_time_sec)

    srs.total_reviews += 1
    srs.last_reviewed_at = timezone.now()

    if is_correct:
        srs.total_correct += 1
        srs.correct_streak += 1
        srs.incorrect_streak = 0

        if quality >= 3:
            srs.repetitions += 1
            srs.interval_index = min(srs.interval_index + 1, len(INTERVALS) - 1)
            srs.interval_days = INTERVALS[srs.interval_index]
            srs.ease_factor = max(1.3, srs.ease_factor + 0.1 - (5 - quality) * 0.08)
        else:
            srs.interval_index = max(0, srs.interval_index - 1)
            srs.interval_days = INTERVALS[srs.interval_index]
    else:
        srs.incorrect_streak += 1
        srs.correct_streak = 0
        srs.repetitions = 0
        srs.interval_index = 0
        srs.interval_days = INTERVALS[0]
        srs.ease_factor = max(1.3, srs.ease_factor - 0.2)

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
