"""HTTP API for the contract clause extractor. Swagger UI at /docs, OpenAPI at /openapi.json.

The organisation comes from the X-Account-Id header set by the gateway, never from the body.
Every extracted value carries a page reference, or it is reported as uncertain. No legal advice.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app import mcp_server
from app import tools as contract_tools
from app.agent import ClauseExtractor
from app.config import Settings, get_settings
from app.llm import CLAUSE_TYPES, build_model
from app.seed import seed
from app.store import Store, build_store

app = FastAPI(
    title="Contract Clause Extractor with Bedrock Governance (ch07)",
    version="0.1.0",
    description="Extracts 12 clause types from one contract at a time into a structured register with page "
                "references, marks uncertain clauses, compares them with the standard library, logs model usage "
                "and cost, and alerts 90 days before renewal. PRD: PRD-CH07-CONTRACT-CLAUSE-EXTRACTOR.",
)


class ErrorOut(BaseModel):
    code: str
    message: str


class ContractIn(BaseModel):
    supplier: str = Field(min_length=1, max_length=120, examples=["Synthetic Supplier Epsilon"])
    title: str = Field(min_length=1, max_length=160)
    text: str = Field(min_length=1, max_length=200_000, description="Synthetic contract text.")


class ContractOut(BaseModel):
    id: str
    supplier: str
    title: str
    status: str


class ClauseOut(BaseModel):
    value: str | None = Field(description="Null when absent or uncertain; never a guess.")
    page: int | None
    uncertain: bool
    present: bool
    standard: str
    deviation: bool | None = Field(description="True if the clause departs from the standard; null if there is no value.")


class RegisterOut(BaseModel):
    id: str
    clauses: dict[str, ClauseOut]


class ExtractOut(BaseModel):
    status: str
    trace: list[str]
    error: str | None = None
    elapsed_s: float
    register: RegisterOut | None = None
    usage: dict[str, Any] | None = None


class AlertOut(BaseModel):
    contract_id: str
    renewal_date: str
    days_left: int


class UsageOut(BaseModel):
    id: str
    contract_id: str
    model_id: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    within_budget: bool


class StandardOut(BaseModel):
    type: str
    heading: str
    standard_phrase: str


_state: dict[str, Any] = {}


def get_store() -> Store:
    return _state["store"]


def get_org_id(request: Request) -> str:
    org_id = request.headers.get("X-Account-Id")
    if not org_id:
        raise HTTPException(status_code=401, detail={"code": "unauthenticated", "message": "X-Account-Id header is required"})
    org = get_store().get("org", org_id)
    if org is None or org.get("status") != "active":
        raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "organisation is not allowed"})
    return org_id


@app.on_event("startup")
def startup() -> None:
    settings: Settings = get_settings()
    store = build_store(settings.database_url)
    seed(store)
    model = build_model(settings)
    _state.update(store=store, settings=settings, model=model)
    mcp_server.bind(store, model, settings)


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
    detail = exc.detail if isinstance(exc.detail, dict) else {"code": "error", "message": str(exc.detail)}
    return JSONResponse(status_code=exc.status_code, content=detail)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"code": "validation_error", "message": "request body is invalid"})


@app.get("/health/live", tags=["health"], summary="Liveness probe")
def live() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready", tags=["health"], summary="Readiness probe")
def ready() -> dict[str, Any]:
    settings = get_settings()
    return {"status": "ok", "model": settings.model_provider, "store": "postgres" if settings.database_url else "memory"}


@app.get("/v1/standards", response_model=list[StandardOut], tags=["standards"], summary="The standard clause library")
def standards() -> list[StandardOut]:
    return [StandardOut(**{k: s[k] for k in StandardOut.model_fields}) for s in sorted(get_store().list("standard"), key=lambda s: s["type"])]


@app.post("/v1/contracts", response_model=ContractOut, status_code=201, tags=["contracts"],
          summary="Upload a synthetic contract", responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})
def upload(body: ContractIn, org_id: str = Depends(get_org_id)) -> ContractOut:
    import uuid
    record = get_store().put("contract", {"id": f"CON-{uuid.uuid4().hex[:6].upper()}", "org_id": org_id, "supplier": body.supplier,
                                          "title": body.title, "text": body.text, "status": "uploaded"})
    return ContractOut(**{k: record[k] for k in ContractOut.model_fields})


@app.get("/v1/contracts", response_model=list[ContractOut], tags=["contracts"], summary="Contracts of the verified organisation",
         responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})
def list_contracts(org_id: str = Depends(get_org_id)) -> list[ContractOut]:
    return [ContractOut(**{k: c[k] for k in ContractOut.model_fields}) for c in get_store().list("contract") if c["org_id"] == org_id]


@app.post("/v1/contracts/{contract_id}/extract", response_model=ExtractOut, tags=["extraction"],
          summary="Extract the 12 clause types and store the register",
          responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 404: {"model": ErrorOut}, 500: {"model": ErrorOut}})
def extract(contract_id: str, org_id: str = Depends(get_org_id)) -> ExtractOut:
    result = ClauseExtractor(get_store(), _state["model"], _state["settings"]).run(org_id, contract_id)
    if result.status == "denied":
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "contract not found"})
    if result.status == "failed":
        raise HTTPException(status_code=500, detail={"code": "extraction_failed", "message": result.error or "failed"})
    return ExtractOut(status=result.status, trace=result.trace, elapsed_s=result.elapsed_s,
                      register=_register_out(result.register), usage=result.usage)


def _register_out(register: dict[str, Any]) -> RegisterOut:
    clauses = {}
    for clause_type in CLAUSE_TYPES:
        c = register["clauses"][clause_type]
        clauses[clause_type] = ClauseOut(value=c["value"], page=c["page"], uncertain=c["uncertain"], present=c["present"],
                                         standard=c["standard"], deviation=c["deviation"])
    return RegisterOut(id=register["id"], clauses=clauses)


@app.get("/v1/contracts/{contract_id}/register", response_model=RegisterOut, tags=["extraction"],
         summary="The stored clause register for a contract",
         responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 404: {"model": ErrorOut}})
def get_register(contract_id: str, org_id: str = Depends(get_org_id)) -> RegisterOut:
    if contract_tools.read_contract(get_store(), org_id, contract_id) is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "contract not found"})
    register = get_store().get("register", contract_id)
    if register is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "no register yet; extract first"})
    return _register_out(register)


@app.get("/v1/alerts/renewals", response_model=list[AlertOut], tags=["alerts"],
         summary="Renewals within the alert window (90 days by default)",
         responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 422: {"model": ErrorOut}})
def renewals(today: str, org_id: str = Depends(get_org_id)) -> list[AlertOut]:
    try:
        day = dt.date.fromisoformat(today)
    except ValueError:
        raise HTTPException(status_code=422, detail={"code": "invalid_date", "message": "today must be an ISO date"})
    return [AlertOut(**a) for a in contract_tools.renewal_alerts(get_store(), org_id, day, _state["settings"].renewal_alert_days)]


@app.get("/v1/usage", response_model=list[UsageOut], tags=["usage"],
         summary="Model invocation log: model id, tokens and cost per contract",
         responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})
def usage(org_id: str = Depends(get_org_id)) -> list[UsageOut]:
    store = get_store()
    mine = {c["id"] for c in store.list("contract") if c["org_id"] == org_id}
    return [UsageOut(**{k: u[k] for k in UsageOut.model_fields}) for u in store.list("invocation") if u["contract_id"] in mine]
