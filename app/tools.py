"""Tools for the clause extractor. Plain Python, used by the agent loop, the REST API and the MCP server.

Each tool declares its permission in TOOL_PERMISSIONS. Reads are scoped to the caller's organisation.
Writes store the register and the usage log only; nothing here gives legal advice or signs anything.
"""

from __future__ import annotations

import datetime as dt
import re
from typing import Any

from app.config import Settings
from app.store import Store

TOOL_PERMISSIONS = {
    "read_contract": "contract:read",
    "find_clauses": "contract:read",
    "check_standard": "standards:read",
    "record_register": "register:write",
    "log_invocation": "usage:write",
}
ALL_SCOPES = frozenset(TOOL_PERMISSIONS.values())
DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PHONE_RE = re.compile(r"\b\d{3}[-. ]\d{3}[-. ]\d{4}\b")


def mask_sensitive(text: str) -> str:
    return PHONE_RE.sub("[phone masked]", EMAIL_RE.sub("[email masked]", text))


def read_contract(store: Store, org_id: str, contract_id: str) -> dict[str, Any] | None:
    """Deny by default: a contract of another organisation is treated as not found."""
    contract = store.get("contract", contract_id)
    if contract is None or contract["org_id"] != org_id:
        return None
    return contract


def check_standard(standards: dict[str, dict[str, Any]], clause_type: str, value: str | None) -> dict[str, Any]:
    """Compares a clause with the standard library. No value means nothing to compare, so no deviation is claimed."""
    standard = standards[clause_type]["standard_phrase"]
    if value is None:
        return {"standard": standard, "deviation": None}
    return {"standard": standard, "deviation": standard.lower() not in value.lower()}


def record_register(store: Store, contract_id: str, clauses: dict[str, dict[str, Any]]) -> dict[str, Any]:
    return store.put("register", {"id": contract_id, "clauses": clauses})


def log_invocation(store: Store, settings: Settings, contract_id: str, model_name: str, usage: dict[str, int]) -> dict[str, Any]:
    cost = round(usage["input_tokens"] / 1000 * settings.input_price_per_1k + usage["output_tokens"] / 1000 * settings.output_price_per_1k, 6)
    return store.put("invocation", {"id": f"INV-{contract_id}-{len(store.list('invocation')) + 1:03d}", "contract_id": contract_id,
                                    "model_id": model_name, "input_tokens": usage["input_tokens"],
                                    "output_tokens": usage["output_tokens"], "cost_usd": cost,
                                    "within_budget": cost <= settings.budget_per_contract_usd})


def renewal_date(register: dict[str, Any]) -> dt.date | None:
    renewal = register["clauses"].get("renewal", {})
    if not renewal.get("value"):
        return None
    match = DATE_RE.search(renewal["value"])
    return dt.date.fromisoformat(match.group(1)) if match else None


def renewal_alerts(store: Store, org_id: str, today: dt.date, window_days: int) -> list[dict[str, Any]]:
    """Contracts whose renewal date falls within the next window_days (inclusive)."""
    alerts = []
    for register in store.list("register"):
        contract = store.get("contract", register["id"])
        if contract is None or contract["org_id"] != org_id:
            continue
        when = renewal_date(register)
        if when and 0 <= (when - today).days <= window_days:
            alerts.append({"contract_id": register["id"], "renewal_date": when.isoformat(), "days_left": (when - today).days})
    return sorted(alerts, key=lambda a: (a["days_left"], a["contract_id"]))
