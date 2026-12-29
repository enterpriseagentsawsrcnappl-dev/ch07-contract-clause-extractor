"""MCP server for the clause extractor (Model Context Protocol, FastMCP).

Run over stdio for an MCP client:  python -m app.mcp_server
The organisation id is the one the host verified; every tool checks the contract belongs to it.
The MCP surface reads registers and extracts; it cannot change a register by hand.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from mcp.server.fastmcp import FastMCP

from app import tools as contract_tools
from app.agent import ClauseExtractor
from app.config import Settings, get_settings
from app.llm import ExtractionModel, build_model
from app.store import Store, build_store

mcp = FastMCP("contract-clause-extractor")
_ctx: dict[str, Any] = {}


def bind(store: Store, model: ExtractionModel, settings: Settings) -> None:
    _ctx.update(store=store, model=model, settings=settings)


def _ensure() -> None:
    if "store" not in _ctx:
        settings = get_settings()
        bind(build_store(settings.database_url), build_model(settings), settings)


@mcp.tool(name="contract.extract")
def contract_extract(org_id: str, contract_id: str) -> dict[str, Any]:
    """Extract the 12 clause types from a contract and store the register. Returns status and trace."""
    _ensure()
    result = ClauseExtractor(_ctx["store"], _ctx["model"], _ctx["settings"]).run(org_id, contract_id)
    return {"status": result.status, "trace": result.trace, "error": result.error}


@mcp.tool(name="register.get")
def register_get(org_id: str, contract_id: str) -> dict[str, Any] | None:
    """The stored clause register for a contract of the organisation, or None."""
    _ensure()
    if contract_tools.read_contract(_ctx["store"], org_id, contract_id) is None:
        raise ValueError("contract not found for this organisation")
    return _ctx["store"].get("register", contract_id)


@mcp.tool(name="renewal.alerts")
def renewal_alerts(org_id: str, today: str) -> list[dict[str, Any]]:
    """Contracts renewing within 90 days of the given ISO date."""
    _ensure()
    return contract_tools.renewal_alerts(_ctx["store"], org_id, dt.date.fromisoformat(today), _ctx["settings"].renewal_alert_days)


if __name__ == "__main__":
    mcp.run()
