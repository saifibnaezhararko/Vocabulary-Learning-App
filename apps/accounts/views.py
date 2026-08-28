from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.views import (
    LoginView,
    LogoutView,
    PasswordChangeView,
)
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.generic import CreateView

from apps.common.images import ImageUploadError, clean_image
from apps.feedback.models import FeatureRequest, Feedback
from apps.vocabulary.models import Bookmark, CustomDeck, Mnemonic, MeaningLanguage
from apps.vocabulary.services.activity import current_streak, overall_stats
from apps.vocabulary.services.gamification import get_profile, goal_progress

AVATARS = ["🦉", "📚", "🧠", "🚀", "🌱", "🐧", "🦊", "⭐", "🔥", "🎯", "🐳", "🍀"]
# Square, and small: an avatar is never drawn larger than 84px.
AVATAR_SIDE = 512


class SignUpView(CreateView):
    form_class = UserCreationForm
    template_name = "accounts/register.html"
    success_url = reverse_lazy("vocabulary:dashboard")


class CustomLoginView(LoginView):
    template_name = "accounts/login.html"
    redirect_authenticated_user = True


class CustomLogoutView(LogoutView):
    next_page = "accounts:login"


class CustomPasswordChangeView(PasswordChangeView):
    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("accounts:profile")

    def form_valid(self, form):
        messages.success(self.request, "Password updated.")
        return super().form_valid(form)


@login_required
def profile(request):
    """Read-only overview: who you are, plus what the SRS knows about you."""
    user = request.user
    prof = get_profile(user)
    stats = overall_stats(user)

    return render(
        request,
        "accounts/profile.html",
        {
            "profile": prof,
            "level": prof.level_progress,
            "goal": goal_progress(user),
            "streak": current_streak(user),
            "stats": stats,
            "bookmarks": Bookmark.objects.filter(user=user).count(),
            "decks": CustomDeck.objects.filter(owner=user).count(),
            "mnemonics": Mnemonic.objects.filter(author=user).count(),
            "requests": FeatureRequest.objects.filter(user=user).count(),
            "feedback_count": Feedback.objects.filter(user=user).count(),
            "days_here": (timezone.localdate() - user.date_joined.date()).days,
        },
    )


@login_required
def profile_edit(request):
    prof = get_profile(request.user)

    if request.method != "POST":
        return render(
            request,
            "accounts/profile_edit.html",
            {"profile": prof, "avatars": AVATARS, "meaning_languages": MeaningLanguage.choices},
        )

    # Everything that can be rejected is checked first: past this point the
    # form saves whole, and a bail-out can't strand a half-written profile
    # pointing at an avatar file that was already deleted.
    photo = request.FILES.get("avatar_image")
    if photo:
        try:
            photo = clean_image(photo, max_side=AVATAR_SIDE, square=True)
        except ImageUploadError as exc:
            messages.error(request, str(exc))
            return redirect("accounts:profile_edit")

    exam_date = None
    raw_date = (request.POST.get("exam_date") or "").strip()
    if raw_date:
        exam_date = parse_date(raw_date)
        if not exam_date:
            messages.error(request, "That exam date did not parse. Use the date picker.")
            return redirect("accounts:profile_edit")

    user = request.user
    user.first_name = (request.POST.get("first_name") or "").strip()[:150]
    user.last_name = (request.POST.get("last_name") or "").strip()[:150]
    user.email = (request.POST.get("email") or "").strip()[:254]
    user.save(update_fields=["first_name", "last_name", "email"])

    avatar = (request.POST.get("avatar_emoji") or "").strip()[:8]
    prof.avatar_emoji = avatar if avatar in AVATARS else prof.avatar_emoji

    if photo:
        prof.avatar_image.delete(save=False)  # drop the file being replaced
        prof.avatar_image = photo
    elif request.POST.get("remove_avatar_image"):
        prof.avatar_image.delete(save=False)
        prof.avatar_image = ""

    prof.display_name = (request.POST.get("display_name") or "").strip()[:50]
    prof.bio = (request.POST.get("bio") or "").strip()[:400]
    prof.native_language = (request.POST.get("native_language") or "").strip()[:40]
    prof.interests = (request.POST.get("interests") or "").strip()[:300]
    prof.exam_name = (request.POST.get("exam_name") or "").strip()[:40]

    try:
        goal = int(request.POST.get("daily_goal") or prof.daily_goal)
    except (TypeError, ValueError):
        goal = prof.daily_goal
    prof.daily_goal = max(5, min(goal, 200))

    prof.exam_date = exam_date

    meaning_language = request.POST.get("meaning_language")
    if meaning_language in MeaningLanguage.values:
        prof.meaning_language = meaning_language

    prof.save(
        update_fields=[
            "avatar_emoji",
            "avatar_image",
            "display_name",
            "bio",
            "native_language",
            "interests",
            "exam_name",
            "daily_goal",
            "exam_date",
            "meaning_language",
        ]
    )
    messages.success(request, "Profile saved.")
    return redirect("accounts:profile")
