from django.urls import path

from . import views

app_name = "grammar"

urlpatterns = [
    path("", views.topic_list, name="topic_list"),
    path("topics/<slug:slug>/", views.topic_detail, name="topic_detail"),
    path("mock-tests/", views.mock_test_list, name="mock_test_list"),
    path("mock-tests/<slug:slug>/", views.mock_test_detail, name="mock_test_detail"),
]
