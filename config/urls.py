"""
URL configuration for vocabpractice project.
"""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("apps.vocabulary.urls")),
    path("accounts/", include("apps.accounts.urls")),
    path("quizzes/", include("apps.quizzes.urls")),
    path("grammar/", include("apps.grammar.urls")),
    path("feedback/", include("apps.feedback.urls")),
]

if settings.DEBUG:
    # Public media only; feedback screenshots deliberately live elsewhere.
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
