from django import forms
from django.contrib.auth.forms import UserCreationForm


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
