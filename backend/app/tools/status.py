"""Order / job status lookup. Needs reference AND matching contact (constitution §3)."""

import logging

from pydantic import BaseModel, ConfigDict, Field

from app.services.phone import normalize_email, normalize_phone
from app.tools.registry import ToolContext, tool

log = logging.getLogger("app.tools")

SAY_NO_MATCH = "I can't share details without matching contact information."


class LookupArgs(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    reference: str = Field(min_length=1, max_length=64, description="Order or job number")
    phone: str | None = Field(default=None, max_length=40)
    email: str | None = Field(default=None, max_length=254)


@tool("lookup_status", "Status of one order or job. Needs the reference number plus the phone "
      "number or email on the record.", LookupArgs)
async def lookup_status(ctx: ToolContext, args: LookupArgs) -> dict:
    phone = normalize_phone(args.phone) if args.phone else None
    email = normalize_email(args.email) if args.email else None
    if not phone and not email:
        return {"ok": False, "say": "To check that, I need the phone number or email used for "
                                    "it."}
    refs = list(dict.fromkeys([args.reference, args.reference.upper()]))
    rows = await ctx.repo.list(
        "status_records",
        [("agent_id", "eq", ctx.agent["id"]), ("reference", "in", refs)],
        limit=5,
    )
    match = next(
        (r for r in rows
         if (phone and r.get("customer_phone") == phone)
         or (email and (r.get("customer_email") or "").lower() == email)),
        None,
    )
    log.info("status_lookup", extra={"reference": args.reference, "ok": match is not None,
                                      "agent_id": ctx.agent.get("id"), "call_id": ctx.call_id})
    if match is None:
        return {"ok": False, "say": SAY_NO_MATCH}
    details = match.get("details") or {}
    say = f"Your {match['kind']} {match['reference']} is: {match['status']}."
    if details.get("eta"):
        say += f" Expected: {details['eta']}."
    return {"ok": True, "ref": match["id"], "kind": match["kind"], "status": match["status"],
            "details": {k: v for k, v in details.items() if k in ("eta", "tracking_url")},
            "say": say}
