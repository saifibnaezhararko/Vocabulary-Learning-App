from django.urls import path

from . import views

app_name = "vocabulary"

urlpatterns = [
    path("", views.home, name="home"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("packs/", views.pack_list, name="pack_list"),
    path("packs/<slug:slug>/", views.pack_detail, name="pack_detail"),
    path("flashcard/<int:word_id>/", views.flashcard, name="flashcard"),
    path("review/", views.review_due, name="review_due"),
    path("bookmark/<int:word_id>/", views.toggle_bookmark, name="toggle_bookmark"),
]
