"""Shared workspace identity. Core commands and data clients need no browser assets."""
from .models import Brick

# Preserved through upgrades and restores. This locates the local root only.
PROJECT_KEY = "52055a18-e083-4509-b7d7-b5d82a02c998"


def build_id():
    return Brick.objects.filter(parent=None, creator=None, creation_key=PROJECT_KEY).values_list(
        "pk", flat=True).first()
