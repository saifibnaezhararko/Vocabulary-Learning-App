from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.quizzes.models import QuizQuestion, QuizSession, QuizType
from apps.quizzes.services.generator import build_pack_quiz
from apps.vocabulary.models import WordPack
from apps.vocabulary.services.srs import apply_quiz_results_to_srs
from apps.vocabulary.services.unlock import is_pack_unlocked, record_quiz_attempt


@login_required
def start_quiz(request, pack_slug):
    pack = get_object_or_404(WordPack, slug=pack_slug, is_active=True)
    if not is_pack_unlocked(request.user, pack):
        return HttpResponseForbidden("Complete the previous pack with at least 60% to unlock this pack.")

    quiz_type = request.GET.get("type", QuizType.ACTIVE_RECALL)
    if quiz_type not in QuizType.values:
        quiz_type = QuizType.ACTIVE_RECALL

    session = QuizSession.objects.create(user=request.user, pack=pack, quiz_type=quiz_type)
    questions = build_pack_quiz(session, quiz_type)

    return render(
        request,
        "quizzes/quiz_session.html",
        {"session": session, "questions": questions, "pack": pack},
    )


@login_required
@require_POST
def submit_answer(request, question_id):
    question = get_object_or_404(QuizQuestion, id=question_id, session__user=request.user)
    user_answer = request.POST.get("answer", "").strip()
    question.user_answer = user_answer
    question.is_correct = user_answer.lower() == question.correct_answer.lower()
    question.answered_at = timezone.now()
    question.save()

    from apps.vocabulary.models import UserWordSRS
    from apps.vocabulary.services.srs import update_srs

    srs, _ = UserWordSRS.objects.get_or_create(user=request.user, word=question.word)
    update_srs(srs, question.is_correct)
    srs.save()

    return render(request, "quizzes/partials/feedback.html", {"question": question})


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
    apply_quiz_results_to_srs(request.user, questions)

    return render(
        request,
        "quizzes/partials/result.html",
        {"session": session, "unlock_result": unlock_result},
    )
