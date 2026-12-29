import datetime as dt

import pytest

from app.agent import ClauseExtractor, ToolDenied
from app.config import Settings
from app.llm import CLAUSE_TYPES, OfflineModel
from app.seed import ORG, labelled_contracts
from app.store import MemoryStore
from app.tools import renewal_date
from app.seed import seed


def _extract(store, contract_id, model=None, org=ORG["id"], scopes=None, settings=None):
    kwargs = {"scopes": scopes} if scopes is not None else {}
    return ClauseExtractor(store, model or OfflineModel(), settings or Settings(), **kwargs).run(org, contract_id)


def _f1(store_truth):
    tp = fp = fn = 0
    for truth, predicted in store_truth:
        for clause_type in CLAUSE_TYPES:
            want = truth[clause_type]
            got = predicted[clause_type]["value"]
            if got is not None and got == want:
                tp += 1
            else:
                if got is not None:
                    fp += 1
                if want is not None:
                    fn += 1
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    return 2 * precision * recall / (precision + recall) if precision + recall else 0.0


def test_clause_extraction_f1_is_at_least_0_85_on_40_labelled_contracts():
    # PRD acceptance: F1 of at least 0.85 on 40 labelled contracts (synthetic, written for this project).
    model = OfflineModel()
    pairs = []
    for item in labelled_contracts(40):
        raw, _ = model.extract(item["text"])
        pairs.append((item["truth"], ClauseExtractor(MemoryStore(), model, Settings())._validate(raw)))
    assert _f1(pairs) >= 0.85, f"F1 {_f1(pairs):.3f}"


def test_every_extracted_value_has_a_page_reference(store):
    result = _extract(store, "CON-3001")
    assert result.status == "registered"
    for clause in result.register["clauses"].values():
        if clause["value"] is not None:
            assert clause["page"] is not None


def test_uncertain_clause_is_marked_and_never_guessed(store):
    result = _extract(store, "CON-3002")
    liability = result.register["clauses"]["liability_cap"]
    assert liability["uncertain"] is True and liability["value"] is None and liability["deviation"] is None


def test_absent_clause_is_reported_as_not_present(store, ):
    store.put("contract", {"id": "CON-NOTERM", "org_id": ORG["id"], "supplier": "s", "title": "t", "status": "uploaded",
                           "text": "1. Governing law. This agreement is governed by the laws of England and Wales.\n"})
    register = _extract(store, "CON-NOTERM").register
    assert register["clauses"]["term"]["present"] is False and register["clauses"]["governing_law"]["value"]


def test_model_value_without_page_reference_is_not_accepted(store):
    class NoPageModel(OfflineModel):
        def extract(self, text):
            return {"term": {"value": "24 months", "page": None, "uncertain": False}}, {"input_tokens": 10, "output_tokens": 5}

    register = _extract(store, "CON-3001", model=NoPageModel()).register
    assert register["clauses"]["term"]["value"] is None and register["clauses"]["term"]["uncertain"] is True


def test_deviation_from_standard_is_flagged(store):
    store.put("contract", {"id": "CON-DEV", "org_id": ORG["id"], "supplier": "s", "title": "t", "status": "uploaded",
                           "text": "[Page 1]\n1. Liability cap. Aggregate liability is limited to 6 months of fees.\n"})
    register = _extract(store, "CON-DEV").register
    assert register["clauses"]["liability_cap"]["deviation"] is True


def test_every_contract_logs_model_id_tokens_and_cost_under_budget(store):
    result = _extract(store, "CON-3001")
    assert result.usage["model_id"] == "offline-heading-rules-v1"
    assert result.usage["within_budget"] is True and result.usage["cost_usd"] < Settings().budget_per_contract_usd


def test_contract_of_another_organisation_is_denied(store):
    assert _extract(store, "CON-3001", org="ORG-OTHER").status == "denied"


def test_agent_without_register_scope_cannot_store(store):
    result = _extract(store, "CON-3001", scopes=frozenset({"contract:read", "standards:read", "usage:write"}))
    assert result.status == "denied" and store.get("register", "CON-3001") is None


def test_model_failure_is_reported_as_failed(store):
    class Broken(OfflineModel):
        def extract(self, text):
            raise RuntimeError("model down")

    result = _extract(store, "CON-3001", model=Broken())
    assert result.status == "failed" and result.error == "RuntimeError"


def test_renewal_date_is_read_from_the_register(store):
    register = _extract(store, "CON-3001").register
    assert renewal_date({"clauses": register["clauses"]}) == dt.date.fromisoformat(
        register["clauses"]["renewal"]["value"].split("on ")[1].split(" ")[0])


def test_tool_denial_raises_inside_the_agent(store):
    agent = ClauseExtractor(store, OfflineModel(), Settings(), scopes=frozenset())
    with pytest.raises(ToolDenied):
        agent._call("record_register", [])
