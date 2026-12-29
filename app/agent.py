"""Clause extraction agent: one extraction agent, run as a plain function-calling loop (no workflow gate).

Loop, for one contract at a time:
  read_contract (org-scoped) -> find_clauses (model, fixed JSON schema) -> validate each clause
  -> check_standard per clause -> record_register -> log_invocation (model id, tokens, cost, budget)

A clause without a page reference is never reported as a value: it is marked uncertain. The agent
gives no legal advice and signs nothing.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from app.config import Settings
from app.llm import CLAUSE_TYPES, ExtractionModel
from app.store import Store
from app.tools import (ALL_SCOPES, TOOL_PERMISSIONS, check_standard, log_invocation, read_contract, record_register)


@dataclass
class RunResult:
    status: str                     # "registered", "denied" or "failed"
    contract_id: str
    register: dict[str, Any] | None = None
    usage: dict[str, Any] | None = None
    trace: list[str] = field(default_factory=list)
    error: str | None = None
    elapsed_s: float = 0.0


class ToolDenied(Exception):
    pass


class ClauseExtractor:
    def __init__(self, store: Store, model: ExtractionModel, settings: Settings, scopes: frozenset[str] = ALL_SCOPES) -> None:
        self._store = store
        self._model = model
        self._settings = settings
        self._scopes = frozenset(scopes)

    def _call(self, tool: str, trace: list[str]) -> None:
        permission = TOOL_PERMISSIONS.get(tool)
        if permission is None or permission not in self._scopes:
            trace.append(f"denied:{tool}")
            raise ToolDenied(tool)
        trace.append(f"tool:{tool}")

    def _standards(self) -> dict[str, dict[str, Any]]:
        return {s["type"]: s for s in self._store.list("standard")}

    @staticmethod
    def _validate(raw: dict[str, Any]) -> dict[str, dict[str, Any]]:
        """Every clause type appears once. A value without a page reference is not accepted."""
        clauses: dict[str, dict[str, Any]] = {}
        for clause_type in CLAUSE_TYPES:
            item = raw.get(clause_type) or {}
            value, page = item.get("value"), item.get("page")
            uncertain = bool(item.get("uncertain")) or value is None or page is None
            clauses[clause_type] = {"value": None if uncertain else value, "page": page, "uncertain": uncertain,
                                    "present": clause_type in raw}
        return clauses

    def run(self, org_id: str, contract_id: str) -> RunResult:
        trace: list[str] = []
        started = time.monotonic()
        contract = read_contract(self._store, org_id, contract_id)
        if contract is None:
            return RunResult("denied", contract_id, trace=["deny:contract_not_found"], error="contract not found",
                             elapsed_s=round(time.monotonic() - started, 3))
        try:
            self._call("read_contract", trace)
            self._call("find_clauses", trace)
            raw, usage = self._model.extract(contract["text"])
            clauses = self._validate(raw)
            self._call("check_standard", trace)
            standards = self._standards()
            for clause_type, clause in clauses.items():
                clause.update(check_standard(standards, clause_type, clause["value"]))
            self._call("record_register", trace)
            register = record_register(self._store, contract_id, clauses)
            self._call("log_invocation", trace)
            invocation = log_invocation(self._store, self._settings, contract_id, self._model.name, usage)
        except ToolDenied as exc:
            return RunResult("denied", contract_id, trace=trace, error=f"tool not granted: {exc}",
                             elapsed_s=round(time.monotonic() - started, 3))
        except Exception as exc:  # reported as failed, never as registered
            trace.append("failed")
            return RunResult("failed", contract_id, trace=trace, error=f"{type(exc).__name__}",
                             elapsed_s=round(time.monotonic() - started, 3))
        return RunResult("registered", contract_id, register=register, usage=invocation, trace=trace,
                         elapsed_s=round(time.monotonic() - started, 3))
