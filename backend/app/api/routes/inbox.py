from fastapi import APIRouter

from app.api.deps import Owner, Paging, Repo, owned
from app.core.errors import NotFoundError
from app.schemas.inbox import InboxItemOut, InboxKind, InboxStatus, InboxUpdate

router = APIRouter(prefix="/inbox", tags=["inbox"])


@router.get("")
async def list_inbox(
    owner: Owner,
    repo: Repo,
    page: Paging,
    status: InboxStatus = "open",
    kind: InboxKind | None = None,
    agent_id: str | None = None,
) -> list[InboxItemOut]:
    """Inbox items: `high` urgency first, then newest first."""
    filters = [("owner_id", "eq", owner.id), ("status", "eq", status)]
    if kind is not None:
        filters.append(("kind", "eq", kind))
    if agent_id is not None:
        await owned(repo, "agents", agent_id, owner)
        filters.append(("agent_id", "eq", agent_id))

    # Two ordered queries joined page-wise: Postgres cannot sort the urgency text by rank.
    high = [*filters, ("urgency", "eq", "high")]
    rest = [*filters, ("urgency", "neq", "high")]
    n_high = await repo.count("inbox_items", high)
    rows: list[dict] = []
    if page.offset < n_high:
        rows = await repo.list(
            "inbox_items", high, order="created_at", desc=True,
            limit=page.limit, offset=page.offset,
        )
    room = page.limit - len(rows)
    if room > 0:
        rows += await repo.list(
            "inbox_items", rest, order="created_at", desc=True,
            limit=room, offset=max(0, page.offset - n_high),
        )
    return [InboxItemOut.model_validate(r) for r in rows]


@router.patch("/{item_id}")
async def update_inbox_item(
    item_id: str, body: InboxUpdate, owner: Owner, repo: Repo
) -> InboxItemOut:
    await owned(repo, "inbox_items", item_id, owner)
    row = await repo.update("inbox_items", item_id, owner.id, {"status": body.status})
    if row is None:
        raise NotFoundError()
    return InboxItemOut.model_validate(row)
