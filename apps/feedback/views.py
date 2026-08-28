from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Exists, OuterRef
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.feedback.models import (
    FeatureRequest,
    FeatureVote,
    Feedback,
    FeedbackKind,
    RequestArea,
    RequestStatus,
)

SORTS = {
    "top": ["-vote_count", "-created_at"],
    "new": ["-created_at"],
    "status": ["status", "-vote_count"],
}


def _board_queryset(user):
    """Requests annotated with whether *this* user has already voted."""
    voted = FeatureVote.objects.filter(request=OuterRef("pk"), user=user)
    return (
        FeatureRequest.objects.select_related("user", "user__profile")
        .annotate(has_voted=Exists(voted))
    )


# ------------------------------------------------------------ feature requests


@login_required
def feature_list(request):
    status = request.GET.get("status") or ""
    sort = request.GET.get("sort") if request.GET.get("sort") in SORTS else "top"
    mine = request.GET.get("mine") == "1"

    requests_qs = _board_queryset(request.user)
    if status in RequestStatus.values:
        requests_qs = requests_qs.filter(status=status)
    if mine:
        requests_qs = requests_qs.filter(user=request.user)
    requests_qs = requests_qs.order_by(*SORTS[sort])

    counts = {
        "all": FeatureRequest.objects.count(),
        "mine": FeatureRequest.objects.filter(user=request.user).count(),
    }

    return render(
        request,
        "feedback/feature_list.html",
        {
            "requests": requests_qs[:100],
            "areas": RequestArea.choices,
            "statuses": RequestStatus.choices,
            "active_status": status,
            "sort": sort,
            "mine": mine,
            "counts": counts,
        },
    )


@login_required
@require_POST
def feature_create(request):
    title = (request.POST.get("title") or "").strip()[:120]
    description = (request.POST.get("description") or "").strip()[:2000]
    area = request.POST.get("area")

    if not title or not description:
        messages.error(request, "A feature request needs both a title and a description.")
        return redirect("feedback:feature_list")

    feature = FeatureRequest.objects.create(
        user=request.user,
        title=title,
        description=description,
        area=area if area in RequestArea.values else RequestArea.OTHER,
    )
    # The author's own vote is implicit — nobody requests something they'd not use.
    FeatureVote.objects.create(request=feature, user=request.user)
    feature.recount_votes()

    messages.success(request, "Request posted. Others can now upvote it.")
    return redirect("feedback:feature_detail", request_id=feature.id)


@login_required
def feature_detail(request, request_id):
    feature = get_object_or_404(_board_queryset(request.user), pk=request_id)
    voters = list(feature.votes.select_related("user", "user__profile")[:12])
    return render(
        request,
        "feedback/feature_detail.html",
        {
            "req": feature,
            "voters": voters,
            "extra_voters": max(feature.vote_count - len(voters), 0),
        },
    )


@login_required
@require_POST
def feature_vote(request, request_id):
    feature = get_object_or_404(FeatureRequest, pk=request_id)
    vote, created = FeatureVote.objects.get_or_create(request=feature, user=request.user)
    if not created:
        vote.delete()
    feature.recount_votes()
    feature.has_voted = created

    if request.htmx:
        return render(request, "feedback/partials/vote_button.html", {"req": feature})
    return redirect("feedback:feature_detail", request_id=feature.id)


@login_required
@require_POST
def feature_delete(request, request_id):
    feature = get_object_or_404(FeatureRequest, pk=request_id, user=request.user)
    if feature.status != RequestStatus.OPEN:
        messages.error(request, "This request is already being worked on — it can't be withdrawn.")
        return redirect("feedback:feature_detail", request_id=feature.id)

    feature.delete()
    messages.success(request, "Request withdrawn.")
    return redirect("feedback:feature_list")


# -------------------------------------------------------------------- feedback


@login_required
def feedback_home(request):
    return render(
        request,
        "feedback/feedback_form.html",
        {
            "kinds": FeedbackKind.choices,
            "entries": Feedback.objects.filter(user=request.user)[:25],
        },
    )


@login_required
@require_POST
def feedback_create(request):
    message = (request.POST.get("message") or "").strip()[:2000]
    if not message:
        messages.error(request, "Tell us a little about what you'd like to say.")
        return redirect("feedback:feedback_home")

    kind = request.POST.get("kind")
    try:
        rating = int(request.POST.get("rating") or 0)
    except (TypeError, ValueError):
        rating = 0

    Feedback.objects.create(
        user=request.user,
        kind=kind if kind in FeedbackKind.values else FeedbackKind.IDEA,
        rating=rating if 1 <= rating <= 5 else None,
        message=message,
        page_url=(request.POST.get("page_url") or "").strip()[:300],
    )
    messages.success(request, "Thank you — your feedback reached the team.")
    return redirect("feedback:feedback_home")
