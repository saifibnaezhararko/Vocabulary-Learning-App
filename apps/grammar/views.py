import markdown
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_POST

from apps.vocabulary.services.activity import record_activity

from .models import GrammarExercise, GrammarTopic, MockTest, MockTestAttempt, MockTestAnswer


@login_required
def topic_list(request):
    topics = GrammarTopic.objects.filter(is_active=True).annotate(
        exercise_count=Count("exercises")
    )
    return render(
        request,
        "grammar/topic_list.html",
        {"topics": topics, "test_count": MockTest.objects.filter(is_active=True).count()},
    )


@login_required
def topic_detail(request, slug):
    topic = get_object_or_404(GrammarTopic, slug=slug, is_active=True)
    topics = list(GrammarTopic.objects.filter(is_active=True).values_list("slug", "title"))
    slugs = [s for s, _ in topics]
    index = slugs.index(topic.slug) if topic.slug in slugs else 0

    return render(
        request,
        "grammar/topic_detail.html",
        {
            "topic": topic,
            "lesson_html": mark_safe(
                markdown.markdown(topic.lesson_markdown, extensions=["tables", "fenced_code"])
            ),
            "exercises": topic.exercises.all()[:10],
            "prev_topic": topics[index - 1] if index > 0 else None,
            "next_topic": topics[index + 1] if index + 1 < len(topics) else None,
        },
    )


@login_required
@require_POST
def check_exercise(request, exercise_id):
    """Grade one practice exercise inline (htmx)."""
    exercise = get_object_or_404(GrammarExercise, pk=exercise_id)
    answer = (request.POST.get("answer") or "").strip()
    is_correct = answer.casefold() == exercise.correct_answer.strip().casefold()
    record_activity(request.user, correct=is_correct)
    return render(
        request,
        "grammar/partials/exercise_feedback.html",
        {"exercise": exercise, "answer": answer, "is_correct": is_correct},
    )


@login_required
def mock_test_list(request):
    tests = MockTest.objects.filter(is_active=True).annotate(
        question_count=Count("mock_questions")
    )
    # Highest completed score per test.
    best: dict[int, int] = {}
    for attempt in MockTestAttempt.objects.filter(
        user=request.user, completed_at__isnull=False
    ).order_by("-score_percent"):
        best.setdefault(attempt.mock_test_id, attempt.score_percent)

    for test in tests:
        test.best_score = best.get(test.id)

    return render(request, "grammar/mock_test_list.html", {"tests": tests})


@login_required
def mock_test_detail(request, slug):
    test = get_object_or_404(MockTest, slug=slug, is_active=True)
    questions = test.mock_questions.select_related("exercise").order_by("order")
    return render(
        request,
        "grammar/mock_test_detail.html",
        {"test": test, "questions": questions},
    )


@login_required
@require_POST
def submit_mock_test(request, slug):
    """Grade a whole mock test in one shot; the attempt is created on submit."""
    test = get_object_or_404(MockTest, slug=slug, is_active=True)
    questions = list(test.mock_questions.select_related("exercise").order_by("order"))
    attempt = MockTestAttempt.objects.create(user=request.user, mock_test=test)

    correct = 0
    for mq in questions:
        selected = (request.POST.get(f"q{mq.exercise_id}") or "").strip()
        is_correct = selected.casefold() == mq.exercise.correct_answer.strip().casefold()
        correct += 1 if is_correct else 0
        MockTestAnswer.objects.update_or_create(
            attempt=attempt,
            exercise=mq.exercise,
            defaults={"selected": selected, "is_correct": is_correct, "order": mq.order},
        )

    total = len(questions)
    attempt.total_questions = total
    attempt.correct_answers = correct
    attempt.score_percent = round(100 * correct / total) if total else 0
    attempt.completed_at = timezone.now()
    attempt.save()

    if correct:
        record_activity(request.user, correct=True, count=correct)
    if total - correct:
        record_activity(request.user, correct=False, count=total - correct)

    return redirect("grammar:mock_test_result", attempt_id=attempt.id)


@login_required
def mock_test_result(request, attempt_id):
    attempt = get_object_or_404(
        MockTestAttempt.objects.select_related("mock_test"), pk=attempt_id, user=request.user
    )
    return render(
        request,
        "grammar/mock_test_result.html",
        {
            "attempt": attempt,
            "answers": attempt.answers.select_related("exercise").order_by("order"),
        },
    )
