from datetime import UTC, datetime

import pytest

import app.tools  # noqa: F401  registers handlers
from app.db.repository import InMemoryRepository
from app.schemas.agent import AgentCreate
from app.tools.registry import ToolContext, run_tool

OWNER = "00000000-0000-0000-0000-0000000000a1"
# Monday 2030-01-07 08:00 Berlin. Salon defaults: closed Mon, Tue-Fri 09-18, Sat 09-14.
NOW = datetime(2030, 1, 7, 7, 0, tzinfo=UTC)


class Env:
    def __init__(self, repo: InMemoryRepository):
        self.repo = repo
        self.now = NOW

    async def agent(self, **fields) -> dict:
        body = {"name": "Desk", "industry": "salon", "business_name": "Cut & Co"} | fields
        row = AgentCreate.model_validate(body).model_dump(mode="json") | {"owner_id": OWNER}
        return await self.repo.insert("agents", row)

    def ctx(self, agent: dict, call_id: str | None = None) -> ToolContext:
        return ToolContext(agent=agent, owner_id=agent["owner_id"], call_id=call_id,
                           repo=self.repo, now=self.now)

    async def run(self, agent: dict, tool_name: str, /, **args) -> dict:
        return await run_tool(tool_name, self.ctx(agent), args)


@pytest.fixture
def env() -> Env:
    return Env(InMemoryRepository())
