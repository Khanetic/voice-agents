"""Tools that hand work to people: messages, tickets, escalations, emergencies."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.services.phone import normalize_email, normalize_phone
from app.tools.registry import ToolContext, tool

SAY_PHONE = "Sorry, I didn't get a valid phone number. Could you say it again, digit by digit?"
SAFETY = {
    "gas": "Please leave the building now, don't touch light switches or flames, and call 112 "
           "or the gas emergency line from outside.",
    "flood": "If it's safe, turn off the main water valve and stay away from electrics. "
             "Call 112 if anyone is in danger.",
    "electrical": "Stay away from the sparks or wires. If it's safe, switch off the main fuse. "
                  "Call 112 if there is smoke or fire.",
    "other": "If anyone is in danger, please call 112 now.",
}


class MessageArgs(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=120)
    phone: str = Field(max_length=40)
    recipient: str | None = Field(default=None, max_length=120)
    reason: str = Field(min_length=1, max_length=1000)


class TicketArgs(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    reason: str = Field(min_length=1, max_length=1000)
    reference: str | None = Field(default=None, max_length=64)
    name: str = Field(min_length=1, max_length=120)
    phone: str | None = Field(default=None, max_length=40)
    email: str | None = Field(default=None, max_length=254)
    category: Literal["return", "complaint", "warranty", "maintenance", "other"] = "other"


class TransferArgs(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    reason: str = Field(min_length=1, max_length=1000)
    name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=40)


class EmergencyArgs(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    kind: Literal["gas", "flood", "electrical", "other"]
    address: str | None = Field(default=None, max_length=300)
    phone: str | None = Field(default=None, max_length=40)


async def _inbox(ctx: ToolContext, **row) -> dict:
    return await ctx.repo.insert("inbox_items", {
        "owner_id": ctx.owner_id, "agent_id": ctx.agent["id"], "call_id": ctx.call_id, **row,
    })


@tool("take_message", "Leave a message for the team: caller's name, phone, who it is for, and "
      "the reason.", MessageArgs)
async def take_message(ctx: ToolContext, args: MessageArgs) -> dict:
    phone = normalize_phone(args.phone)
    if phone is None:
        return {"ok": False, "say": SAY_PHONE}
    body = (f"For: {args.recipient}\n" if args.recipient else "") + args.reason
    item = await _inbox(ctx, kind="message", caller_name=args.name, caller_phone=phone, body=body)
    who = args.recipient or "the team"
    return {"ok": True, "ref": item["id"],
            "say": f"Thanks {args.name}, I've passed your message to {who}. "
                   "They'll call you back."}


@tool("create_ticket", "Open a support ticket (return, complaint, warranty, maintenance). Needs a "
      "name and a phone number or email.", TicketArgs)
async def create_ticket(ctx: ToolContext, args: TicketArgs) -> dict:
    phone = normalize_phone(args.phone) if args.phone else None
    email = normalize_email(args.email) if args.email else None
    if args.phone and phone is None:
        return {"ok": False, "say": SAY_PHONE}
    if args.email and email is None:
        return {"ok": False, "say": "Sorry, that email doesn't look right. Could you spell it?"}
    if not phone and not email:
        return {"ok": False, "say": "What's the best phone number or email to reach you?"}
    lines = [f"Category: {args.category}"]
    if args.reference:
        lines.append(f"Reference: {args.reference}")
    if email:
        lines.append(f"Email: {email}")
    lines.append(args.reason)
    item = await _inbox(ctx, kind="ticket", caller_name=args.name, caller_phone=phone,
                        body="\n".join(lines))
    return {"ok": True, "ref": item["id"],
            "say": f"I've opened a {args.category} ticket for you, {args.name}. "
                   "The team will get back to you."}


@tool("transfer_to_human", "Ask a person to call the caller back soon (urgent handover).",
      TransferArgs)
async def transfer_to_human(ctx: ToolContext, args: TransferArgs) -> dict:
    phone = normalize_phone(args.phone) if args.phone else None
    if args.phone and phone is None:
        return {"ok": False, "say": SAY_PHONE}
    item = await _inbox(ctx, kind="escalation", urgency="high", caller_name=args.name,
                        caller_phone=phone, body=args.reason)
    say = "I've asked a member of the team to call you back as soon as possible."
    if phone is None:
        say += " What's the best number to reach you?"
    return {"ok": True, "ref": item["id"], "say": say}


@tool("flag_emergency", "Report an emergency (gas, flood, electrical) so the team acts now. "
      "Give the safety instruction first.", EmergencyArgs)
async def flag_emergency(ctx: ToolContext, args: EmergencyArgs) -> dict:
    phone = normalize_phone(args.phone) if args.phone else None
    body = f"EMERGENCY ({args.kind})" + (f"\nAddress: {args.address}" if args.address else "")
    item = await _inbox(ctx, kind="emergency", urgency="high", caller_phone=phone, body=body)
    return {"ok": True, "ref": item["id"],
            "say": f"{SAFETY[args.kind]} I've alerted the team as an emergency."}
