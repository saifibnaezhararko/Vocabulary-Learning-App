from django.urls import path

from . import views

app_name = "vocabulary"

urlpatterns = [
    path("", views.home, name="home"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("stats/", views.stats, name="stats"),
    path("packs/", views.pack_list, name="pack_list"),
    path("packs/<slug:slug>/", views.pack_detail, name="pack_detail"),
    path("words/", views.word_search, name="word_search"),
    path("words/<int:word_id>/", views.word_detail, name="word_detail"),
    path("flashcard/<int:word_id>/", views.flashcard, name="flashcard"),
    path("flashcard/<int:word_id>/rate/", views.rate_word, name="rate_word"),
    path("review/", views.review_due, name="review_due"),
    path("bookmarks/", views.bookmark_list, name="bookmark_list"),
    path("bookmark/<int:word_id>/", views.toggle_bookmark, name="toggle_bookmark"),
    path("bookmark/<int:word_id>/note/", views.save_bookmark_note, name="save_bookmark_note"),
]
