"""Importing this package registers every tool handler in `registry.TOOLS`."""

from app.tools import booking, business, call_control, inbox, status  # noqa: F401  (registration)
