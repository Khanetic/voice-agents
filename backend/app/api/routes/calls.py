from fastapi import APIRouter

from app.api.deps import Owner, Paging, Repo, owned
from app.schemas.call import CallOut, CallSummaryOut

router = APIRouter(prefix="/calls", tags=["calls"])


@router.get("")
async def list_calls(
    owner: Owner, repo: Repo, page: Paging, agent_id: str | None = None
) -> list[CallSummaryOut]:
    """Calls, newest first. No transcripts here."""
    filters = [("owner_id", "eq", owner.id)]
    if agent_id is not None:
        await owned(repo, "agents", agent_id, owner)
        filters.append(("agent_id", "eq", agent_id))
    rows = await repo.list(
        "calls", filters, order="started_at", desc=True, limit=page.limit, offset=page.offset
    )
    return [CallSummaryOut.model_validate(r) for r in rows]


@router.get("/{call_id}")
async def get_call(call_id: str, owner: Owner, repo: Repo) -> CallOut:
    """One call with transcript, summary and tool events."""
    return CallOut.model_validate(await owned(repo, "calls", call_id, owner))
