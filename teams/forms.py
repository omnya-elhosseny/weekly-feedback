from django import forms
from django.contrib.auth.forms import UserCreationForm
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from teams.models import TeamSchedule


class InitialSetupForm(UserCreationForm):
    team_name = forms.CharField(max_length=150, label="Team name")

    class Meta(UserCreationForm.Meta):
        fields = ("username",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.order_fields(("team_name", "username", "password1", "password2"))


class MemberCreationForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        fields = ("username",)


class TeamScheduleForm(forms.ModelForm):
    timezone = forms.CharField(
        max_length=64,
        help_text="Use an IANA timezone, such as Europe/Cairo or America/New_York.",
    )

    class Meta:
        model = TeamSchedule
        fields = (
            "cycle_start_time",
            "retrospective_open_time",
            "cycle_close_time",
            "timezone",
        )
        widgets = {
            "cycle_start_time": forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
            "retrospective_open_time": forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
            "cycle_close_time": forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
        }

    def clean_timezone(self):
        timezone_name = self.cleaned_data["timezone"].strip()
        try:
            ZoneInfo(timezone_name)
        except (ValueError, ZoneInfoNotFoundError):
            raise forms.ValidationError("Enter a valid IANA timezone.")
        return timezone_name

    def clean(self):
        cleaned_data = super().clean()
        start_time = cleaned_data.get("cycle_start_time")
        retrospective_time = cleaned_data.get("retrospective_open_time")
        close_time = cleaned_data.get("cycle_close_time")
        if start_time and retrospective_time and start_time >= retrospective_time:
            self.add_error(
                "retrospective_open_time",
                "Retrospective opening must be after the cycle start time.",
            )
        if retrospective_time and close_time and retrospective_time >= close_time:
            self.add_error(
                "cycle_close_time",
                "Cycle closure must be after the retrospective opening time.",
            )
        return cleaned_data
