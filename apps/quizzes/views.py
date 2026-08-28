from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.quizzes.models import QuizQuestion, QuizSession, QuizType
from apps.quizzes.services.generator import build_pack_quiz
from apps.vocabulary.models import UserWordSRS, WordPack
from apps.vocabulary.services.activity import record_activity
from apps.vocabulary.services.gamification import get_profile
from apps.vocabulary.services.srs import apply_quiz_results_to_srs, update_srs
from apps.vocabulary.services.unlock import (
    is_pack_unlocked,
    locked_response,
    record_quiz_attempt,
)

def _question_context(question: QuizQuestion) -> dict:
    """Everything a question/feedback partial needs to drive the stepper."""
    session = question.session
    total = session.questions.count()
    next_question = (
        session.questions.filter(order__gt=question.order).order_by("order").first()
    )
    return {
        "question": question,
        "session": session,
        "total": total,
        "position": question.order,
        "percent": round(100 * question.order / total) if total else 0,
        "next_question": next_question,
        "is_last": next_question is None,
    }


@login_required
def start_quiz(request, pack_slug):
    pack = get_object_or_404(WordPack, slug=pack_slug, is_active=True)
    if not is_pack_unlocked(request.user, pack):
        return locked_response(request, pack)

    quiz_type = request.GET.get("type", QuizType.ACTIVE_RECALL)
    if quiz_type not in QuizType.values:
        quiz_type = QuizType.ACTIVE_RECALL

    session = QuizSession.objects.create(user=request.user, pack=pack, quiz_type=quiz_type)
    lang = get_profile(request.user).meaning_language
    questions = build_pack_quiz(session, quiz_type, lang)

    if not questions:
        session.delete()
        messages.warning(
            request,
            f"No {QuizType(quiz_type).label} questions can be built for this pack yet — "
            "those words have no synonym/antonym data.",
        )
        return redirect("vocabulary:pack_detail", slug=pack.slug)

    context = {"pack": pack, **_question_context(questions[0])}
    return render(request, "quizzes/quiz_session.html", context)


@login_required
def question(request, question_id):
    q = get_object_or_404(
        QuizQuestion.objects.select_related("session", "word"),
        id=question_id,
        session__user=request.user,
    )
    return render(request, "quizzes/partials/question.html", _question_context(q))


@login_required
@require_POST
def submit_answer(request, question_id):
    q = get_object_or_404(
        QuizQuestion.objects.select_related("session", "word"),
        id=question_id,
        session__user=request.user,
    )
    user_answer = request.POST.get("answer", "").strip()
    q.user_answer = user_answer
    q.is_correct = user_answer.casefold() == q.correct_answer.casefold()
    q.answered_at = timezone.now()
    q.save(update_fields=["user_answer", "is_correct", "answered_at"])

    srs, _ = UserWordSRS.objects.get_or_create(user=request.user, word=q.word)
    update_srs(srs, q.is_correct)
    srs.save()
    record_activity(request.user, correct=q.is_correct)

    return render(request, "quizzes/partials/feedback.html", _question_context(q))


@login_required
@require_POST
def finish_quiz(request, session_id):
    session = get_object_or_404(QuizSession, id=session_id, user=request.user)
    questions = session.questions.all()
    total = questions.count()
    correct = questions.filter(is_correct=True).count()
    score = round(100 * correct / total) if total else 0

    session.total_questions = total
    session.correct_answers = correct
    session.score_percent = score
    session.passed = score >= session.pack.unlock_threshold
    session.completed_at = timezone.now()
    session.save()

    unlock_result = record_quiz_attempt(request.user, session.pack, score)
    apply_quiz_results_to_srs(request.user, questions.filter(answered_at__isnull=False))

    return render(
        request,
        "quizzes/partials/result.html",
        {
            "session": session,
            "unlock_result": unlock_result,
            "missed": questions.filter(is_correct=False).select_related("word")[:10],
            "unanswered": questions.filter(answered_at__isnull=True).count(),
        },
    )
