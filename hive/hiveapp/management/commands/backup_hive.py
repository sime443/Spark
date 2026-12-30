import sqlite3
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from hiveapp.recovery import backup, RecoveryError


class Command(BaseCommand):
    help = "Create a standalone Spark SQLite snapshot and .sha256 file at a new path."

    def add_arguments(self, parser):
        parser.add_argument("destination", type=Path)

    def handle(self, destination, **options):
        try:
            backup(Path(settings.DATABASES["default"]["NAME"]), destination.absolute())
        except (OSError, sqlite3.Error, RecoveryError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write("Verified snapshot saved. Protect both the database and .sha256 file.")
