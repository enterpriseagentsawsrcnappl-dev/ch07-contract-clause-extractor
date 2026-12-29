H = {"X-Account-Id": "ORG-PROC-01"}


def test_health_live(client):
    assert client.get("/health/live").json() == {"status": "ok"}


def test_missing_and_unknown_organisation_headers(client):
    assert client.get("/v1/contracts").json()["code"] == "unauthenticated"
    assert client.get("/v1/contracts", headers={"X-Account-Id": "ORG-NOPE"}).status_code == 403


def test_standards_are_listed(client):
    standards = client.get("/v1/standards").json()
    assert len(standards) == 12 and all(s["standard_phrase"] for s in standards)


def test_upload_extract_and_read_register(client):
    created = client.post("/v1/contracts", json={"supplier": "Synthetic Supplier Epsilon", "title": "Test",
                                                 "text": "[Page 1]\n1. Term. The initial term is 36 months.\n"}, headers=H).json()
    done = client.post(f"/v1/contracts/{created['id']}/extract", headers=H).json()
    assert done["status"] == "registered" and done["register"]["clauses"]["term"]["page"] == 1
    assert client.get(f"/v1/contracts/{created['id']}/register", headers=H).json()["id"] == created["id"]


def test_extract_of_another_organisations_contract_is_404(client):
    assert client.post("/v1/contracts/CON-3001/extract", headers={"X-Account-Id": "ORG-PROC-01"}).status_code == 200
    r = client.get("/v1/contracts/CON-3001/register", headers={"X-Account-Id": "ORG-OTHER"})
    assert r.status_code == 403


def test_register_before_extraction_is_404(client):
    created = client.post("/v1/contracts", json={"supplier": "s", "title": "t", "text": "x"}, headers=H).json()
    assert client.get(f"/v1/contracts/{created['id']}/register", headers=H).status_code == 404


def test_renewal_alert_endpoint(client):
    client.post("/v1/contracts/CON-3001/extract", headers=H)
    alerts = client.get("/v1/alerts/renewals?today=2026-06-01", headers=H).json()
    assert isinstance(alerts, list)
    assert client.get("/v1/alerts/renewals?today=not-a-date", headers=H).status_code == 422


def test_usage_log_lists_model_and_cost(client):
    client.post("/v1/contracts/CON-3001/extract", headers=H)
    usage = client.get("/v1/usage", headers=H).json()
    assert usage and usage[0]["model_id"] and usage[0]["cost_usd"] >= 0


def test_contract_body_is_validated(client):
    assert client.post("/v1/contracts", json={"supplier": "", "title": "t", "text": "x"}, headers=H).status_code == 422


def test_openapi_documents_every_route(client):
    spec = client.get("/openapi.json").json()
    for path in ("/v1/standards", "/v1/contracts", "/v1/contracts/{contract_id}/extract",
                 "/v1/contracts/{contract_id}/register", "/v1/alerts/renewals", "/v1/usage"):
        operation = next(iter(spec["paths"][path].values()))
        assert "summary" in operation and operation.get("tags")
