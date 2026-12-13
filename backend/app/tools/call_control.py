from pydantic import BaseModel, ConfigDict

from app.tools.registry import ToolContext, tool


class NoArgs(BaseModel):
    model_config = ConfigDict(extra="ignore")


@tool("end_call", "End the conversation politely when the caller is done.", NoArgs)
async def end_call(ctx: ToolContext, args: NoArgs) -> dict:
    return {"ok": True, "end": True, "say": "Thanks for calling. Goodbye!"}
