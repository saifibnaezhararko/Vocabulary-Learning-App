"""
URL configuration for the Lexora project.
"""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from apps.common.views import stored_media

admin.site.site_header = "Lexora admin"
admin.site.site_title = "Lexora admin"
admin.site.index_title = "Lexora"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("apps.vocabulary.urls")),
    path("accounts/", include("apps.accounts.urls")),
    path("quizzes/", include("apps.quizzes.urls")),
    path("grammar/", include("apps.grammar.urls")),
    path("feedback/", include("apps.feedback.urls")),
]

# Public media only; feedback screenshots deliberately live elsewhere, behind a
# view that checks who is asking.
if settings.DB_BACKED_MEDIA:
    # Nothing on disk to serve — the bytes are rows, so a view hands them out.
    urlpatterns += [
        path(f"{settings.MEDIA_URL.lstrip('/')}<path:name>", stored_media, name="stored-media"),
    ]
elif settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
