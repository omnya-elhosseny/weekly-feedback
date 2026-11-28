from django import forms
from django.core.exceptions import ValidationError
from django.forms import ModelForm

from feedback.models import Feedback


class FeedbackSubmissionForm(ModelForm):
    class Meta:
        model = Feedback
        fields = ("start_text", "stop_text", "continue_text")
        widgets = {
            "start_text": forms.Textarea(attrs={"rows": 4}),
            "stop_text": forms.Textarea(attrs={"rows": 4}),
            "continue_text": forms.Textarea(attrs={"rows": 4}),
        }
        labels = {
            "start_text": "Start",
            "stop_text": "Stop",
            "continue_text": "Continue",
        }

    def clean(self):
        cleaned_data = super().clean()
        if not any(
            cleaned_data.get(field, "").strip()
            for field in ("start_text", "stop_text", "continue_text")
        ):
            raise ValidationError("Enter feedback in at least one category.")
        return cleaned_data
