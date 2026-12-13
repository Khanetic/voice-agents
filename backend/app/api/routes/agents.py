from fastapi import APIRouter, Response
from pydantic import ValidationError

from app.api.deps import Owner, Paging, Repo, as_422, owned
from app.core.errors import NotFoundError
from app.schemas.agent import EDITABLE_FIELDS, AgentCreate, AgentOut, AgentUpdate

router = APIRouter(prefix="/agents", tags=["agents"])


@router.get("")
async def list_agents(owner: Owner, repo: Repo, page: Paging) -> list[AgentOut]:
    """List your agents, newest first."""
    rows = await repo.list(
        "agents", [("owner_id", "eq", owner.id)], order="created_at", desc=True,
        limit=page.limit, offset=page.offset,
    )
    return [AgentOut.from_row(r) for r in rows]


@router.post("", status_code=201)
async def create_agent(body: AgentCreate, owner: Owner, repo: Repo) -> AgentOut:
    """Create an agent. Missing optional fields come from the industry template."""
    row = await repo.insert("agents", body.model_dump(mode="json") | {"owner_id": owner.id})
    return AgentOut.from_row(row)


@router.get("/{agent_id}")
async def get_agent(agent_id: str, owner: Owner, repo: Repo) -> AgentOut:
    return AgentOut.from_row(await owned(repo, "agents", agent_id, owner))


@router.patch("/{agent_id}")
async def update_agent(agent_id: str, body: AgentUpdate, owner: Owner, repo: Repo) -> AgentOut:
    """Partial update. The merged agent is validated again (e.g. new industry vs. tools)."""
    current = await owned(repo, "agents", agent_id, owner)
    patch = body.model_dump(exclude_unset=True)
    merged = {k: current.get(k) for k in EDITABLE_FIELDS} | patch
    try:
        valid = AgentCreate.model_validate(merged)
    except ValidationError as e:
        raise as_422(e) from e
    changes = valid.model_dump(mode="json", include=set(patch))
    if not changes:
        return AgentOut.from_row(current)
    row = await repo.update("agents", agent_id, owner.id, changes)
    if row is None:
        raise NotFoundError()
    return AgentOut.from_row(row)


@router.delete("/{agent_id}", status_code=204)
async def delete_agent(agent_id: str, owner: Owner, repo: Repo) -> Response:
    """Delete an agent and its calls, bookings, inbox items and status records."""
    if not await repo.delete("agents", agent_id, owner.id):
        raise NotFoundError()
    return Response(status_code=204)
