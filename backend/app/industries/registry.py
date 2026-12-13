"""Industry registry, loaded from `templates/*.yaml` at import.

A bad template (unknown tool, missing AI disclosure, ...) stops the app from starting.
"""

from pathlib import Path
from typing import Any

import yaml

from app.industries.model import IndustryTemplate

TEMPLATE_DIR = Path(__file__).parent / "templates"


def load_templates(directory: Path = TEMPLATE_DIR) -> dict[str, IndustryTemplate]:
    templates: dict[str, IndustryTemplate] = {}
    for path in sorted(directory.glob("*.yaml")):
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
            template = IndustryTemplate.model_validate(data)
        except Exception as e:  # re-raised with the file name
            raise RuntimeError(f"invalid industry template {path.name}: {e}") from e
        if template.key != path.stem:
            raise RuntimeError(f"{path.name}: key {template.key!r} must match the file name")
        templates[template.key] = template
    if not templates:
        raise RuntimeError(f"no industry templates in {directory}")
    return templates


REGISTRY: dict[str, IndustryTemplate] = load_templates()


def get_template(key: str | None) -> IndustryTemplate | None:
    return REGISTRY.get(key) if key else None


def effective_tools(agent: Any) -> list[str]:
    """Tool gate: template tools ∩ enabled_tools (or all template tools). Template order kept."""
    get = agent.get if isinstance(agent, dict) else lambda k: getattr(agent, k, None)
    template = get_template(get("industry"))
    if template is None:
        return []
    enabled = get("enabled_tools")
    if enabled is None:
        return list(template.tools)
    return [t for t in template.tools if t in set(enabled)]
