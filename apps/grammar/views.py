import markdown
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render
from django.utils.safestring import mark_safe

from .models import GrammarExercise, GrammarTopic, MockTest


@login_required
def topic_list(request):
    topics = GrammarTopic.objects.filter(is_active=True)
    return render(request, "grammar/topic_list.html", {"topics": topics})


@login_required
def topic_detail(request, slug):
    topic = get_object_or_404(GrammarTopic, slug=slug, is_active=True)
    lesson_html = mark_safe(markdown.markdown(topic.lesson_markdown))
    exercises = topic.exercises.all()[:10]
    return render(
        request,
        "grammar/topic_detail.html",
        {"topic": topic, "lesson_html": lesson_html, "exercises": exercises},
    )


@login_required
def mock_test_list(request):
    tests = MockTest.objects.filter(is_active=True)
    return render(request, "grammar/mock_test_list.html", {"tests": tests})


@login_required
def mock_test_detail(request, slug):
    test = get_object_or_404(MockTest, slug=slug, is_active=True)
    questions = test.mock_questions.select_related("exercise").order_by("order")
    return render(request, "grammar/mock_test_detail.html", {"test": test, "questions": questions})
