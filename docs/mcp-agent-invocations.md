# MCP and agent tool invocations

This sequence shows how the extraction loop checks each tool against `TOOL_PERMISSIONS` in `app/tools.py` before calling it, and how the MCP server in `app/mcp_server.py` exposes the same extraction plus two reads. The `contract.extract` tool runs the same `ClauseExtractor` as the REST route, so the same scope checks apply. Reads of the register and the renewal alerts are scoped to the organisation passed by the host.

```mermaid
sequenceDiagram
  participant H as MCP host
  participant MCP as app/mcp_server.py
  participant A as app/agent.py ClauseExtractor
  participant T as app/tools.py
  participant S as app/store.py Store
  H->>MCP: contract.extract(org_id, contract_id)
  MCP->>A: run, each tool checked against TOOL_PERMISSIONS
  loop read_contract, find_clauses, check_standard, record_register, log_invocation
    A->>A: _call(tool), denied if scope missing
    A->>T: run tool
    T->>S: read or write
  end
  A-->>MCP: status, trace, error
  MCP-->>H: result
  H->>MCP: register.get(org_id, contract_id)
  MCP->>T: read_contract scope check, then stored register
  MCP-->>H: register or null
  H->>MCP: renewal.alerts(org_id, today)
  MCP->>T: renewal_alerts within 90 days
  MCP-->>H: alerts
```
