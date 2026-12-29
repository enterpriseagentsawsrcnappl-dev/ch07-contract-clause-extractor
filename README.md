# Contract Clause Extractor with Bedrock Governance (ch07)

A single extraction agent reads one supplier contract at a time and writes a register of 12 clause types.
Each value carries the page it came from. A clause with no page reference, or with ambiguous wording, is
marked uncertain and never guessed. Each clause is compared with a standard clause library, every model call is
logged with model id, tokens and cost, and renewals inside 90 days raise an alert. The agent gives no legal advice.

Contracts are synthetic. No personal data is used.

## Architecture and flow diagrams

Full diagrams, each with a short description, are in `docs/`: [architecture](docs/architecture.md), [request flow](docs/request-flow.md), [agentic flow](docs/agentic-flow.md), [MCP and agent invocations](docs/mcp-agent-invocations.md).

```mermaid
flowchart LR
  API["REST API app/main.py"] --> Extractor["ClauseExtractor app/agent.py"]
  MCP["MCP server app/mcp_server.py"] --> Extractor
  Extractor --> Tools["app/tools.py"]
  Tools --> Store["app/store.py Store"]
  Extractor --> Model["app/llm.py ExtractionModel"]
```

```mermaid
sequenceDiagram
  participant C as Client
  participant API as app/main.py
  participant A as ClauseExtractor
  C->>API: POST /v1/contracts/{id}/extract with X-Account-Id
  API->>A: run(org_id, contract_id)
  A-->>API: registered, denied or failed
  API-->>C: ExtractOut
```

```mermaid
stateDiagram-v2
  [*] --> ReadContract
  ReadContract --> FindClauses: contract found
  ReadContract --> Denied: not in organisation
  FindClauses --> Validate
  Validate --> CheckStandard
  CheckStandard --> RecordRegister
  RecordRegister --> LogInvocation
  LogInvocation --> Registered
  Registered --> [*]
  Denied --> [*]
```

```mermaid
sequenceDiagram
  participant H as MCP host
  participant MCP as app/mcp_server.py
  participant A as ClauseExtractor
  H->>MCP: contract.extract(org_id, contract_id)
  MCP->>A: run, each tool checked against TOOL_PERMISSIONS
  A-->>MCP: status and trace
  MCP-->>H: result
```

## Architecture

```
POST /v1/contracts/{id}/extract -> agent.py ClauseExtractor (plain loop; one contract at a time)
  read_contract (org-scoped; another org's contract is not found)
  -> find_clauses (llm.py: OfflineModel rules over numbered headings, or BedrockModel with a fixed JSON schema)
  -> validate: every type present once; a value without a page reference becomes uncertain
  -> check_standard per clause (deviation = the standard phrase is absent; no value means no claim)
  -> record_register -> log_invocation (model id, input and output tokens, cost, within-budget flag)
```

- The 12 types: term, renewal, termination_notice, liability_cap, indemnity, data_protection, governing_law,
  payment_terms, confidentiality, service_levels, insurance, subcontracting.
- Renewal alerts: `renewal_alerts` returns contracts whose renewal date is 0 to 90 days after `today`.
- Cost: `input_tokens / 1000 * price + output_tokens / 1000 * price` with illustrative prices from config.
- Guardrails: `BedrockModel` passes a Bedrock Guardrail id when `CONTRACT_GUARDRAIL_ID` is set. Not called in tests.

## Endpoints

Swagger UI: `http://localhost:19007/docs`. OpenAPI: `/openapi.json`. The organisation comes from `X-Account-Id`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/health/live`, `/health/ready` | Health probes |
| GET | `/v1/standards` | The standard clause library |
| POST | `/v1/contracts` | Upload a synthetic contract (201) |
| GET | `/v1/contracts` | Contracts of the organisation |
| POST | `/v1/contracts/{id}/extract` | Extract and store the register (404 for another org's contract; 500 on model failure) |
| GET | `/v1/contracts/{id}/register` | The stored register |
| GET | `/v1/alerts/renewals?today=YYYY-MM-DD` | Renewals within 90 days |
| GET | `/v1/usage` | Invocation log: model id, tokens, cost |

## MCP tools

`python -m app.mcp_server`: `contract.extract`, `register.get`, `renewal.alerts`.

## Run with Docker Compose

```
docker compose up --build
curl -s -X POST -H "X-Account-Id: ORG-PROC-01" http://localhost:19007/v1/contracts/CON-3002/extract
curl -s -H "X-Account-Id: ORG-PROC-01" "http://localhost:19007/v1/alerts/renewals?today=2026-07-01"
docker compose down
```

Ports: API `19007`, PostgreSQL (pgvector) `25007`.

## Tests

```
python -m pytest -q tests/unit --cov=app --cov-report=term
```

Measured: **31 passed**. Coverage of `app/`: **89%** in total; **91%** with `app/store.py` left out.

Acceptance criteria turned into tests:

- Clause extraction F1 of at least 0.85 on 40 labelled contracts: `test_clause_extraction_f1_is_at_least_0_85_on_40_labelled_contracts`.
  Measured F1 = 1.00. **Caveat:** the 40 contracts are generated from one template with known truth, so a perfect
  score only shows the rules read this template. It says nothing about real contracts, which need a labelled set of real
  or public documents.
- Every extracted value has a page reference: `test_every_extracted_value_has_a_page_reference`, and a model value
  without a page is rejected (`test_model_value_without_page_reference_is_not_accepted`).
- Uncertain clauses are never guessed: `test_uncertain_clause_is_marked_and_never_guessed`.
- Model invocation logging: `test_every_contract_logs_model_id_tokens_and_cost_under_budget` checks the log record. It does not check the AWS account setting.
- Cost per contract under the budget: same test, against `CONTRACT_BUDGET_PER_CONTRACT_USD` (offline cost is near zero).
- Alert 90 days before renewal: `test_renewal_alert_window_is_90_days` (inside the window alerts; 91 days out does not).

Safety rules as tests: another organisation's contract is denied; an agent without `register:write` cannot store;
a model failure is reported as `failed`; deviations are flagged against the standard library; contact details are masked.

## Verified with Docker Compose

Run on this machine: `/health/live` and `/health/ready` returned 200. `POST /v1/contracts/CON-3002/extract` returned `registered` with the trace `read_contract, find_clauses, check_standard, record_register, log_invocation`; the term clause (48 months) was flagged as a deviation from the 36-month standard, and the liability cap was marked uncertain. `GET /v1/usage` listed the invocation with model id, tokens and cost (`within_budget: true`). The renewal alert for `today=2026-07-01` returned an empty list, as expected for a 2027 renewal.

## Not exercised

- Amazon Bedrock (model access and invocation) and Bedrock Guardrails: `BedrockModel` is code only; neither was called.
- Amazon Bedrock Knowledge Bases (clause standards): the standard library is a table in the store.
- Amazon S3 (contract files): contracts are uploaded as text through the API.
- Amazon DynamoDB (register): PostgreSQL stands in. Amazon CloudWatch (logs and cost dashboards): not wired; the usage log is in the store.
- "Model invocation logging is on in the account" and "cost under budget on real contracts" need the AWS account.
- F1 on real labelled contracts: not measured.
- Production readiness is not claimed.
