# Agentic flow: the clause extraction loop

This state diagram shows one run of `ClauseExtractor.run` in `app/agent.py`, for one contract at a time. The run moves through the org-scoped read, the model extraction and validation, the standard check, the register write and the usage log. An uncertain clause is stored as uncertain rather than guessed, and a missing scope or any other error ends the run without a registered result.

```mermaid
stateDiagram-v2
  [*] --> ReadContract
  ReadContract --> Denied: contract not in this organisation
  ReadContract --> FindClauses: contract found
  FindClauses --> Validate: model returns clauses
  Validate --> CheckStandard: each clause type present once, missing page marks uncertain
  CheckStandard --> RecordRegister: deviation flagged against standard
  RecordRegister --> LogInvocation: register stored
  LogInvocation --> Registered: usage logged
  FindClauses --> Denied: scope missing
  RecordRegister --> Denied: scope missing
  LogInvocation --> Denied: scope missing
  FindClauses --> Failed: model error
  RecordRegister --> Failed: storage error
  Registered --> [*]
  Denied --> [*]
  Failed --> [*]
```
