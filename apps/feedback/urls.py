from django.urls import path

from . import views

app_name = "feedback"

urlpatterns = [
    # Feedback to the team
    path("", views.feedback_home, name="feedback_home"),
    path("send/", views.feedback_create, name="feedback_create"),
    path("<int:feedback_id>/screenshot/", views.feedback_screenshot, name="feedback_screenshot"),
    # Public idea board
    path("ideas/", views.feature_list, name="feature_list"),
    path("ideas/new/", views.feature_create, name="feature_create"),
    path("ideas/<int:request_id>/", views.feature_detail, name="feature_detail"),
    path("ideas/<int:request_id>/vote/", views.feature_vote, name="feature_vote"),
    path("ideas/<int:request_id>/delete/", views.feature_delete, name="feature_delete"),
]
