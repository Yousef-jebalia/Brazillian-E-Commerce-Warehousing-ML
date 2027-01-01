from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models


class DashboardUserManager(UserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault("role", User.Role.OWNER)
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    class Role(models.TextChoices):
        STOCKS = "stocks", "Stocks"
        PRODUCTION = "production", "Production"
        DISTRIBUTION = "distribution", "Distribution"
        OWNER = "owner", "Owner"

    role = models.CharField(max_length=16, choices=Role.choices, default=Role.STOCKS)

    objects = DashboardUserManager()
