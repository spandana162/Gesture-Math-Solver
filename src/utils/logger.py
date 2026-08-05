"""Centralised logging configuration.

A single place to configure log formatting means every module can simply call
``get_logger(__name__)`` and inherit consistent behaviour.
"""

from __future__ import annotations

import logging
import os
import sys

_CONFIGURED = False

#: Log level can be overridden with the MATHSOLVER_LOGLEVEL environment variable.
_DEFAULT_LEVEL = os.environ.get("MATHSOLVER_LOGLEVEL", "INFO").upper()


def _configure_root() -> None:
    """Configure the root logger exactly once per process."""
    global _CONFIGURED
    if _CONFIGURED:
        return

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        logging.Formatter(
            fmt="%(asctime)s | %(levelname)-8s | %(name)-22s | %(message)s",
            datefmt="%H:%M:%S",
        )
    )

    root = logging.getLogger("mathsolver")
    root.setLevel(getattr(logging, _DEFAULT_LEVEL, logging.INFO))
    root.addHandler(handler)
    root.propagate = False

    _CONFIGURED = True


def get_logger(name: str) -> logging.Logger:
    """Return a namespaced logger.

    Args:
        name: Usually ``__name__`` from the calling module.

    Returns:
        A configured :class:`logging.Logger` instance.
    """
    _configure_root()
    short = name.split(".")[-1]
    return logging.getLogger(f"mathsolver.{short}")
