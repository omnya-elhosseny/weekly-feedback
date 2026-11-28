from django.contrib import messages
from django.db import IntegrityError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from cycles.models import Cycle
from feedback.forms import FeedbackSubmissionForm
from feedback.models import Feedback
from feedback.queries import can_view_shared_board, personal_feedback_queryset
from feedback.services import (
    FeedbackAlreadySubmitted,
    FeedbackUnavailable,
    delete_feedback,
    edit_feedback,
    submit_feedback,
)
from teams.decorators import active_team_member_required


@active_team_member_required
@require_http_methods(["GET", "POST"])
def submit(request):
    membership = request.team_membership
    cycle = Cycle.objects.filter(
        team=membership.team,
        state__in=(Cycle.State.OPEN, Cycle.State.RETROSPECTIVE),
    ).first()
    if cycle is None:
        return render(
            request,
            "feedback/submit.html",
            {"page_title": "Your feedback", "cycle": None},
        )

    existing_entry = personal_feedback_queryset(
        request.user,
        membership,
    ).filter(cycle=cycle).first()
    if existing_entry is not None:
        if request.method == "POST":
            messages.error(request, "You have already submitted feedback for this cycle.")
            return redirect("feedback_submission")
        return render(
            request,
            "feedback/submit.html",
            {
                "page_title": "Your feedback",
                "cycle": cycle,
                "entry": existing_entry,
                "show_board_link": cycle.state == Cycle.State.RETROSPECTIVE,
            },
        )

    form = FeedbackSubmissionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            submit_feedback(request.user, cycle.pk, form.cleaned_data)
        except FeedbackAlreadySubmitted:
            messages.error(request, "You have already submitted feedback for this cycle.")
            return redirect("feedback_submission")
        except FeedbackUnavailable:
            raise Http404
        except Cycle.DoesNotExist as error:
            raise Http404 from error
        except IntegrityError:
            form.add_error(None, "Your feedback could not be saved. Please try again.")
        else:
            messages.success(request, "Your feedback has been submitted.")
            return redirect("feedback_submission")

    return render(
        request,
        "feedback/submit.html",
        {"page_title": "Your feedback", "cycle": cycle, "form": form},
    )


@active_team_member_required
def board(request, cycle_id):
    cycle = get_object_or_404(
        Cycle,
        pk=cycle_id,
        team=request.team_membership.team,
        state=Cycle.State.RETROSPECTIVE,
    )
    has_submitted = can_view_shared_board(request.user, request.team_membership, cycle)

    categories = []
    if has_submitted:
        entries = Feedback.objects.filter(cycle=cycle).select_related("author")
        for field, label in (
            ("start_text", "Start"),
            ("stop_text", "Stop"),
            ("continue_text", "Continue"),
        ):
            category_entries = [
                {"author": entry.author, "text": getattr(entry, field)}
                for entry in entries
                if getattr(entry, field).strip()
            ]
            if category_entries:
                categories.append({"label": label, "entries": category_entries})

    return render(
        request,
        "feedback/board.html",
        {
            "categories": categories,
            "cycle": cycle,
            "has_submitted": has_submitted,
            "page_title": "Retrospective board",
        },
    )


@active_team_member_required
@require_http_methods(["GET", "POST"])
def edit(request, feedback_id):
    entry = get_object_or_404(
        personal_feedback_queryset(request.user, request.team_membership)
        .select_related("cycle"),
        pk=feedback_id,
    )
    if entry.cycle.state not in (Cycle.State.OPEN, Cycle.State.RETROSPECTIVE):
        raise Http404

    form = FeedbackSubmissionForm(request.POST or None, instance=entry)
    if request.method == "POST" and form.is_valid():
        try:
            edit_feedback(request.user, entry.pk, form.cleaned_data)
        except FeedbackUnavailable as error:
            raise Http404 from error
        except Feedback.DoesNotExist as error:
            raise Http404 from error
        messages.success(request, "Your feedback has been updated.")
        return redirect("feedback_submission")

    return render(
        request,
        "feedback/edit.html",
        {"entry": entry, "form": form, "page_title": "Edit your feedback"},
    )


@active_team_member_required
@require_http_methods(["GET", "POST"])
def remove(request, feedback_id):
    entry = get_object_or_404(
        personal_feedback_queryset(request.user, request.team_membership)
        .select_related("cycle"),
        pk=feedback_id,
    )
    if entry.cycle.state not in (Cycle.State.OPEN, Cycle.State.RETROSPECTIVE):
        raise Http404

    if request.method == "POST":
        try:
            delete_feedback(request.user, entry.pk)
        except FeedbackUnavailable as error:
            raise Http404 from error
        except Feedback.DoesNotExist as error:
            raise Http404 from error
        messages.success(request, "Your feedback has been deleted.")
        return redirect("feedback_submission")

    return render(
        request,
        "feedback/remove.html",
        {"entry": entry, "page_title": "Delete your feedback"},
    )
