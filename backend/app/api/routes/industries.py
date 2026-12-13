from typing import Any

from fastapi import APIRouter

from app.industries.registry import REGISTRY

router = APIRouter(prefix="/industries", tags=["industries"])


@router.get("")
def list_industries() -> list[dict[str, Any]]:
    """Industry templates for the agent wizard (public; no prompts or policies)."""
    return [t.public() for t in REGISTRY.values()]
