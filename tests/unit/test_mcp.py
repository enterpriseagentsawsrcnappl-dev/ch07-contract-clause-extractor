import asyncio

import pytest

from app import mcp_server
from app.config import Settings
from app.llm import OfflineModel


def _call(name, args):
    return asyncio.run(mcp_server.mcp.call_tool(name, args))


def test_mcp_exposes_extract_register_and_alerts():
    names = {t.name for t in asyncio.run(mcp_server.mcp.list_tools())}
    assert names == {"contract.extract", "register.get", "renewal.alerts"}


def test_mcp_extract_runs_for_the_verified_org(store):
    mcp_server.bind(store, OfflineModel(), Settings())
    assert "registered" in str(_call("contract.extract", {"org_id": "ORG-PROC-01", "contract_id": "CON-3001"}))


def test_mcp_register_refuses_other_organisations(store):
    mcp_server.bind(store, OfflineModel(), Settings())
    with pytest.raises(Exception):
        _call("register.get", {"org_id": "ORG-OTHER", "contract_id": "CON-3001"})
