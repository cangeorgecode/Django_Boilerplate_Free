from django.db import models
from django.contrib.auth.models import User

class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    avatar = models.ImageField(upload_to='avatars/', null=True, blank=True, default='default_avatar.png')

    def __str__(self):
        return f"{self.user.username}'s Profile"


def _has_active_subscription(self):
    from billing.entitlements import has_active_subscription
    return has_active_subscription(self)


def _current_plan(self):
    from billing.entitlements import current_plan
    return current_plan(self)


# Entitlement API lives on the user object: user.has_active_subscription()
# and user.current_plan(). All feature gating goes through these two.
User.add_to_class("has_active_subscription", _has_active_subscription)
User.add_to_class("current_plan", _current_plan)