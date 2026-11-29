from django import forms
from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.forms import UserCreationForm
from django.core.exceptions import ValidationError
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from teams.models import Invitation, TeamSchedule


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


class InvitationForm(forms.ModelForm):
    class Meta:
        model = Invitation
        fields = ("email",)

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()


class InvitationAcceptanceForm(forms.Form):
    username = forms.CharField(max_length=150)
    password1 = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput,
    )
    password2 = forms.CharField(
        label="Confirm password",
        strip=False,
        widget=forms.PasswordInput,
    )

    def __init__(self, *args, invitation, **kwargs):
        super().__init__(*args, **kwargs)
        self.invitation = invitation
        user_model = get_user_model()
        email_field = user_model.get_email_field_name()
        self.existing_user = user_model._default_manager.filter(
            **{f"{email_field}__iexact": invitation.email}
        ).first()
        self.fields["username"].max_length = user_model._meta.get_field(
            user_model.USERNAME_FIELD
        ).max_length
        if self.existing_user is not None and not self.is_bound:
            self.initial["username"] = getattr(
                self.existing_user, user_model.USERNAME_FIELD
            )

    def clean_username(self):
        user_model = get_user_model()
        username_field = user_model.USERNAME_FIELD
        value = self.cleaned_data["username"].strip()
        field = user_model._meta.get_field(username_field)
        field.clean(value, self.existing_user)
        matches = user_model._default_manager.filter(
            **{f"{username_field}__iexact": value}
        )
        if self.existing_user is not None:
            matches = matches.exclude(pk=self.existing_user.pk)
        if matches.exists():
            raise ValidationError("That username is already in use.")
        return value

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get("password1")
        password2 = cleaned_data.get("password2")
        if password1 and password2:
            if password1 != password2:
                self.add_error("password2", "The two password fields didn’t match.")
            else:
                user = self.existing_user or get_user_model()()
                setattr(user, get_user_model().USERNAME_FIELD, cleaned_data.get("username", ""))
                setattr(user, get_user_model().get_email_field_name(), self.invitation.email)
                try:
                    password_validation.validate_password(password1, user=user)
                except ValidationError as error:
                    self.add_error("password2", error)
        return cleaned_data
