from django.contrib import messages
from django.db import IntegrityError
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from cycles.models import Cycle
from feedback.forms import FeedbackSubmissionForm
from feedback.models import Feedback
from feedback.services import (
    FeedbackAlreadySubmitted,
    FeedbackUnavailable,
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

    existing_entry = Feedback.objects.filter(
        cycle=cycle,
        author=request.user,
    ).first()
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
