# Request flow: extracting one contract

This sequence follows one `POST /v1/contracts/{id}/extract` request from the organisation header check through the clause extraction to the stored register and the usage log. A contract of another organisation is not found, and each clause is validated and checked against the standard library before the register is written. The response returns the register and the usage record.

```mermaid
sequenceDiagram
  participant C as Client
  participant API as app/main.py
  participant A as app/agent.py ClauseExtractor
  participant T as app/tools.py
  participant M as app/llm.py ExtractionModel
  participant S as app/store.py Store
  C->>API: POST /v1/contracts/CON-3002/extract with X-Account-Id
  API->>A: run(org_id, contract_id)
  A->>T: read_contract(org_id, contract_id)
  T->>S: read contract
  alt contract not in this organisation
    A-->>API: denied
    API-->>C: 404
  else contract found
    A->>M: extract(contract text), fixed clause schema
    M-->>A: clause values with page references, usage
    A->>A: _validate, missing page makes clause uncertain
    A->>T: check_standard per clause
    T->>S: read standard library
    A->>T: record_register
    T->>S: store register
    A->>T: log_invocation, model id, tokens, cost
    T->>S: store usage record
    A-->>API: registered with register and usage
    API-->>C: ExtractOut
  end
```
