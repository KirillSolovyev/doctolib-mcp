"""MCP tools for finding Doctolib appointments."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date
from typing import Any

from mcp.server.mcpserver import Context, MCPServer
from mcp_types import ToolAnnotations

from .client import DoctolibClient, booking_url

INSTRUCTIONS = """Use these tools to find appointments on doctolib.fr.
Before any search or other tool call, ask whether the patient has an active Carte Vitale or French health insurance
coverage, and whether they have a mutuelle or other complementary health insurance. Do not continue until both answers
are known; "I don't know" is acceptable. Do not ask for card numbers, Social Security numbers, member numbers, or documents.
Then ask for the speciality, town or postcode, and acceptable dates. Use find_practitioner for a named practitioner and
suggest_keywords when the speciality is unclear. Check visit motive restrictions before choosing a slot.
Give the user the booking link so they can book in Doctolib."""


@asynccontextmanager
async def lifespan(_: MCPServer):
    client = DoctolibClient()
    try:
        yield client
    finally:
        await client.close()


mcp = MCPServer(
    name="doctolib",
    title="Doctolib",
    description="Search doctolib.fr practitioners and free appointment slots.",
    instructions=INSTRUCTIONS,
    lifespan=lifespan,
)


def _client(ctx: Context) -> DoctolibClient:
    return ctx.request_context.lifespan_context


@mcp.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=True))
async def suggest_keywords(query: str, ctx: Context) -> dict[str, Any]:
    """Find Doctolib speciality, procedure, or practitioner names that match a short query."""
    return await _client(ctx).suggest(query)


@mcp.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=True))
async def find_practitioner(name: str, ctx: Context, city: str | None = None) -> dict[str, Any]:
    """Find a Doctolib practitioner or clinic by name, optionally filtered by city."""
    return await _client(ctx).find_practitioner(name, city)


@mcp.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=True))
async def search_practitioners(
    keyword: str,
    location: str,
    ctx: Context,
    radius_km: float = 10,
    page: int = 0,
    available_within_days: int | None = None,
    telehealth: bool | None = None,
) -> dict[str, Any]:
    """Search Doctolib near a French postcode or town.

    keyword is a Doctolib speciality or procedure slug, such as medecin-generaliste or
    dermatologue. page starts at 0.
    """
    if not 0 < radius_km <= 100:
        raise ValueError("radius_km must be between 0 and 100")
    if page < 0:
        raise ValueError("page must be 0 or greater")
    if available_within_days is not None and not 1 <= available_within_days <= 90:
        raise ValueError("available_within_days must be between 1 and 90")
    return await _client(ctx).search(keyword, location, radius_km, page, available_within_days, telehealth)


@mcp.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=True))
async def practitioner_profile(profile_slug: str, ctx: Context) -> dict[str, Any]:
    """Show visit motives, agendas, restrictions, public fees, payment methods, and opening hours.

    Fees come from the practitioner's public Doctolib profile. matching_fees contains only fees with
    the same name as the visit motive. Check the full fee list when there is no exact match.
    """
    return await _client(ctx).practitioner(profile_slug)


@mcp.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=True))
async def availability(
    visit_motive_id: int,
    agenda_ids: list[int],
    ctx: Context,
    practice_id: int | None = None,
    start_date: date | None = None,
    days: int = 14,
    telehealth: bool = False,
) -> dict[str, Any]:
    """List free slots for one visit motive over 1 to 45 Paris calendar days.

    Results include only dates in the requested range. Slots also show substitute practitioners
    when Doctolib reports them. next_slot_after_range is set only when the range has no slots.
    """
    return await _client(ctx).availability(visit_motive_id, agenda_ids, practice_id, start_date, days, telehealth)


@mcp.tool(annotations=ToolAnnotations(read_only_hint=True))
def get_booking_url(profile_url: str, practice_id: int, visit_motive_id: int, telehealth: bool = False) -> str:
    """Build a Doctolib booking link with the practice and visit motive preselected."""
    return booking_url(profile_url, practice_id, visit_motive_id, telehealth)


def main() -> None:
    mcp.run()
