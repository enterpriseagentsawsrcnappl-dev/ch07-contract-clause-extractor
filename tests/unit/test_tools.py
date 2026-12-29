import datetime as dt

from app.config import Settings
from app.seed import CLAUSE_TYPES
from app.tools import (check_standard, log_invocation, mask_sensitive, read_contract, renewal_alerts,
                       renewal_date)
from app.seed import ORG


def test_contract_of_another_organisation_is_not_visible(store):
    assert read_contract(store, ORG["id"], "CON-3001") is not None
    assert read_contract(store, "ORG-OTHER", "CON-3001") is None


def test_standard_check_flags_a_departure_and_claims_nothing_without_a_value(store):
    standards = {s["type"]: s for s in store.list("standard")}
    assert check_standard(standards, "liability_cap", "limited to 6 months of fees")["deviation"] is True
    assert check_standard(standards, "liability_cap", "limited to 12 months of fees")["deviation"] is False
    assert check_standard(standards, "liability_cap", None)["deviation"] is None


def test_invocation_log_has_model_tokens_cost_and_budget_flag(store):
    settings = Settings(budget_per_contract_usd=0.05)
    entry = log_invocation(store, settings, "CON-3001", "offline-heading-rules-v1",
                           {"input_tokens": 1000, "output_tokens": 500})
    assert entry["model_id"] and entry["input_tokens"] == 1000 and entry["cost_usd"] > 0
    assert entry["within_budget"] is True


def test_renewal_alert_window_is_90_days(store):
    from app.agent import ClauseExtractor
    from app.config import Settings as S
    ClauseExtractor(store, __import__("app.llm", fromlist=["OfflineModel"]).OfflineModel(), S()).run(ORG["id"], "CON-3001")
    register = store.get("register", "CON-3001")
    when = renewal_date(register)
    assert when is not None
    inside = renewal_alerts(store, ORG["id"], when - dt.timedelta(days=90), 90)
    outside = renewal_alerts(store, ORG["id"], when - dt.timedelta(days=91), 90)
    assert [a["contract_id"] for a in inside] == ["CON-3001"] and outside == []


def test_contact_details_are_masked():
    text = mask_sensitive("contact legal@example.com or 555-010-2030")
    assert "legal@example.com" not in text and "555-010-2030" not in text


def test_all_twelve_clause_types_are_defined():
    assert len(CLAUSE_TYPES) == 12
