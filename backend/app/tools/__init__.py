"""Importing this package registers every tool handler in `registry.TOOLS`."""

from app.tools import booking, business  # noqa: F401  (registration side effect)
