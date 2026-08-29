from django.urls import path

from . import views

app_name = "vocabulary"

urlpatterns = [
    path("", views.home, name="home"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("stats/", views.stats, name="stats"),
    path("achievements/", views.achievements, name="achievements"),
    path("leaderboard/", views.leaderboard, name="leaderboard"),
    path("achievements/goal/", views.set_daily_goal, name="set_daily_goal"),
    path("meaning-language/toggle/", views.toggle_meaning_language, name="toggle_meaning_language"),
    # Browse
    path("packs/", views.pack_list, name="pack_list"),
    path("packs/<slug:slug>/", views.pack_detail, name="pack_detail"),
    path("words/", views.word_search, name="word_search"),
    path("words/add/", views.word_add, name="word_add"),
    path("words/mine/", views.my_words, name="my_words"),
    path("words/<int:word_id>/", views.word_detail, name="word_detail"),
    path("words/<int:word_id>/remove/", views.word_remove, name="word_remove"),
    # Review
    path("flashcard/<int:word_id>/", views.flashcard, name="flashcard"),
    path("flashcard/<int:word_id>/rate/", views.rate_word, name="rate_word"),
    path("review/", views.review_due, name="review_due"),
    # Magoosh-style flashcard decks
    path("flashcards/", views.flashcard_decks, name="flashcard_decks"),
    path("flashcards/study/", views.flashcard_study, name="flashcard_study"),
    path("flashcards/grade/", views.flashcard_grade, name="flashcard_grade"),
    path("flashcards/finish/", views.flashcard_finish, name="flashcard_finish"),
    path("flashcards/reset/", views.flashcard_reset, name="flashcard_reset"),
    # Practice modes
    path("rush/", views.rush_setup, name="rush_setup"),
    path("rush/play/", views.rush_play, name="rush_play"),
    path("rush/finish/", views.rush_finish, name="rush_finish"),
    path("dictation/", views.dictation, name="dictation"),
    path("match/", views.match_game, name="match_game"),
    path("learn/", views.learn_mode, name="learn_mode"),
    path("session/finish/", views.session_finish, name="session_finish"),
    path("roots/", views.roots, name="roots"),
    path("constellation/", views.constellation, name="constellation"),
    path("confusables/", views.confusables, name="confusables"),
    path("picture-vocab/", views.picture_vocab, name="picture_vocab"),
    # AI-powered
    path("debate/", views.debate_home, name="debate_home"),
    path("debate/start/", views.debate_start, name="debate_start"),
    path("debate/<int:session_id>/reply/", views.debate_reply, name="debate_reply"),
    path("words/<int:word_id>/examples/", views.generate_examples, name="generate_examples"),
    # Ambient reader
    path("reader/", views.reader, name="reader"),
    path("reader/transform/", views.reader_transform, name="reader_transform"),
    # Forecast
    path("flashback/", views.flashback, name="flashback"),
    path("forecast/", views.forecast, name="forecast"),
    path("forecast/exam-date/", views.set_exam_date, name="set_exam_date"),
    path("interests/", views.set_interests, name="set_interests"),
    # Bookmarks
    path("bookmarks/", views.bookmark_list, name="bookmark_list"),
    path("bookmark/<int:word_id>/", views.toggle_bookmark, name="toggle_bookmark"),
    path("bookmark/<int:word_id>/note/", views.save_bookmark_note, name="save_bookmark_note"),
    # Mnemonics
    path("words/<int:word_id>/mnemonic/", views.add_mnemonic, name="add_mnemonic"),
    path("mnemonic/<int:mnemonic_id>/vote/", views.vote_mnemonic, name="vote_mnemonic"),
    # Custom decks
    path("decks/", views.deck_list, name="deck_list"),
    path("decks/new/", views.deck_create, name="deck_create"),
    path("decks/<int:deck_id>/", views.deck_detail, name="deck_detail"),
    path("decks/<int:deck_id>/study/", views.deck_study, name="deck_study"),
    path("decks/<int:deck_id>/cards/", views.card_create, name="card_create"),
    path("cards/<int:card_id>/delete/", views.card_delete, name="card_delete"),
    path("cards/<int:card_id>/rate/", views.card_rate, name="card_rate"),
    # Utilities
    path("api/search/", views.search_api, name="search_api"),
    path("export/", views.export_words, name="export_words"),
]
