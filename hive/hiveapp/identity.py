"""An explicitly invoked local contributor. Never provide a web login or staff role."""
from django.contrib.auth import get_user_model
from django.db import transaction


ASSISTANT_NAME = "Local helper"


@transaction.atomic
def helper_account():
    users = get_user_model().objects
    match = users.select_for_update().filter(username__iexact=ASSISTANT_NAME)
    if not match.exists():
        return users.create_user(username=ASSISTANT_NAME, password=None, first_name="Local helper", last_name="AI")
    user = match.get()
    if (user.username != ASSISTANT_NAME or user.has_usable_password() or user.last_name != "AI" or
            user.is_staff or user.is_superuser or not user.is_active):
        raise ValueError("A different account already uses this name. It has not been changed.")
    return user
