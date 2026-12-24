"""The app's version and build time, shown on /uptime and in the API docs.

Bump ``__version__`` with each release worth naming. The build time needs no
care: the Dockerfile writes it whenever the backend code changes.
"""

from pathlib import Path

__version__ = "1.0.1"

_BUILD_STAMP = Path("/etc/trailhunt-built-at")


def built_at() -> str | None:
    """ISO build time of this image; None outside a built production image."""
    try:
        return _BUILD_STAMP.read_text().strip() or None
    except OSError:
        return None
