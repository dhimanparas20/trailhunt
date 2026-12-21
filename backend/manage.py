#!/usr/bin/env python
"""Django's command-line utility for administrative tasks.

Points IPYTHONDIR at the repo ``.ipython`` profile (persistent history +
ghost suggestions + rich/autoreload startup — the in60z shell setup), so
``manage.py shell`` picks it up on the host and inside the BE container.
"""

import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "core.settings")
os.environ.setdefault("IPYTHONDIR", str(BASE_DIR / ".ipython"))


def main():
    """Run administrative tasks."""
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
