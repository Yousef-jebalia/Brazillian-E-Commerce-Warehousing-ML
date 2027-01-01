from django import forms
from django.contrib.auth.forms import UserCreationForm

from .models import User


class SignUpForm(UserCreationForm):
    role = forms.ChoiceField(
        choices=[
            (User.Role.STOCKS, User.Role.STOCKS.label),
            (User.Role.PRODUCTION, User.Role.PRODUCTION.label),
            (User.Role.DISTRIBUTION, User.Role.DISTRIBUTION.label),
            (User.Role.OWNER, User.Role.OWNER.label),
        ],
        initial=User.Role.STOCKS,
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "role")

    field_order = ("username", "role", "password1", "password2")
