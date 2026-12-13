"""Shared route dependencies and helpers."""

from typing import Annotated

from fastapi import Depends
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError

from app.core.errors import NotFoundError
from app.core.security import CurrentUser, get_current_user
from app.db.repository import Repository, get_repository
from app.schemas.common import Page

Owner = Annotated[CurrentUser, Depends(get_current_user)]
Repo = Annotated[Repository, Depends(get_repository)]
Paging = Annotated[Page, Depends()]


async def owned(repo: Repository, table: str, id: str, owner: CurrentUser) -> dict:
    """Row of this owner or 404 (also for other owners' rows and malformed ids)."""
    row = await repo.get(table, str(id), owner_id=owner.id)
    if row is None:
        raise NotFoundError()
    return row


def as_422(e: ValidationError) -> RequestValidationError:
    """Turn a model error raised inside a route into the usual 422 response."""
    return RequestValidationError(e.errors(include_url=False, include_context=False))
