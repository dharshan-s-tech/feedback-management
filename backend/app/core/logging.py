from __future__ import annotations
import logging
import sys

from app.core.config import settings


def configure_logging() -> None:
    """Sends the opsdesk.* loggers to stdout at LOG_LEVEL, where the container runtime collects them."""
    root = logging.getLogger("opsdesk")
    if root.handlers:
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    root.addHandler(handler)
    root.setLevel(settings.LOG_LEVEL)
    root.propagate = False
