from django.urls import path

from . import views

app_name = "quizzes"

urlpatterns = [
    path("start/<slug:pack_slug>/", views.start_quiz, name="start"),
    path("question/<int:question_id>/", views.question, name="question"),
    path("answer/<int:question_id>/", views.submit_answer, name="submit_answer"),
    path("finish/<int:session_id>/", views.finish_quiz, name="finish"),
]
