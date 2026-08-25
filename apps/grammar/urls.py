from django.urls import path

from . import views

app_name = "grammar"

urlpatterns = [
    path("", views.topic_list, name="topic_list"),
    path("topics/<slug:slug>/", views.topic_detail, name="topic_detail"),
    path("exercise/<int:exercise_id>/check/", views.check_exercise, name="check_exercise"),
    path("mock-tests/", views.mock_test_list, name="mock_test_list"),
    path("mock-tests/<slug:slug>/", views.mock_test_detail, name="mock_test_detail"),
    path("mock-tests/<slug:slug>/submit/", views.submit_mock_test, name="submit_mock_test"),
    path("attempts/<int:attempt_id>/", views.mock_test_result, name="mock_test_result"),
]
