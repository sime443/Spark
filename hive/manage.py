import os
import sys

from django.core.management import execute_from_command_line


if __name__ == "__main__":
    module = "hiveapp.testing" if sys.argv[1:2] == ["test"] else "hiveapp.settings"
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", module)
    execute_from_command_line(sys.argv)
