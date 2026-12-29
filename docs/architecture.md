# Architecture: contract clause extractor

This diagram shows the extraction agent, the tools it calls and the stores it writes to. The REST routes in `app/main.py` and the MCP server in `app/mcp_server.py` both run the `ClauseExtractor` in `app/agent.py`, which reads contracts through the organisation scope and writes the register and the usage log. The Bedrock, Bedrock Guardrails, Knowledge Bases and PostgreSQL parts are optional or stand-ins and are not called in the unit tests.

```mermaid
flowchart LR
  Org["Organisation, sets X-Account-Id"] --> API["app/main.py REST routes"]
  MCPHost["MCP host"] --> MCP["app/mcp_server.py FastMCP tools"]
  API --> Agent["app/agent.py ClauseExtractor"]
  MCP --> Agent
  API --> Tools["app/tools.py tools and TOOL_PERMISSIONS"]
  MCP --> Tools
  Agent --> Tools
  Agent --> Model["app/llm.py ExtractionModel"]
  Tools --> Standards["check_standard, standard clause library"]
  Tools --> Store["app/store.py Store"]
  Model --> Offline["OfflineModel, rules over numbered headings"]
  Model --> Bedrock["BedrockModel, fixed JSON schema, Guardrail id optional, not called in tests"]
  Store --> Postgres["PostgresStore, local stand-in for DynamoDB"]
  Store --> Memory["MemoryStore, tests and demo"]
```
