"""Demo data: a synthetic organisation, a clause standard library and synthetic supplier contracts.

Contracts are invented text, not public or real agreements. Personal contact details are fake.
"""

from __future__ import annotations

from typing import Any

from app.store import Store

ORG = {"id": "ORG-PROC-01", "name": "Procurement (synthetic)", "status": "active"}

# The 12 clause types the extractor returns, with the standard phrase each must contain.
CLAUSE_TYPES = [
    {"type": "term", "heading": "Term", "standard_phrase": "36 months"},
    {"type": "renewal", "heading": "Renewal", "standard_phrase": "manual renewal"},
    {"type": "termination_notice", "heading": "Termination notice", "standard_phrase": "90 days"},
    {"type": "liability_cap", "heading": "Liability cap", "standard_phrase": "12 months of fees"},
    {"type": "indemnity", "heading": "Indemnity", "standard_phrase": "mutual"},
    {"type": "data_protection", "heading": "Data protection", "standard_phrase": "UK GDPR"},
    {"type": "governing_law", "heading": "Governing law", "standard_phrase": "England and Wales"},
    {"type": "payment_terms", "heading": "Payment terms", "standard_phrase": "30 days"},
    {"type": "confidentiality", "heading": "Confidentiality", "standard_phrase": "five years"},
    {"type": "service_levels", "heading": "Service levels", "standard_phrase": "99.9%"},
    {"type": "insurance", "heading": "Insurance", "standard_phrase": "professional indemnity"},
    {"type": "subcontracting", "heading": "Subcontracting", "standard_phrase": "prior written consent"},
]

SUPPLIERS = ["Synthetic Supplier Alpha", "Synthetic Supplier Beta", "Synthetic Supplier Gamma", "Synthetic Supplier Delta"]


def _clause_text(clause: str, i: int) -> str:
    texts = {
        "term": f"The initial term is {24 + (i % 3) * 12} months from the effective date.",
        "renewal": f"This agreement auto-renews on 2027-{1 + i % 12:02d}-{10 + i % 15:02d} unless cancelled.",
        "termination_notice": "Either party may terminate on 90 days written notice.",
        "liability_cap": "Aggregate liability is limited to 12 months of fees paid under this agreement.",
        "indemnity": "The indemnity obligations are mutual between the parties.",
        "data_protection": "Personal data is processed under UK GDPR and the attached data processing terms.",
        "governing_law": "This agreement is governed by the laws of England and Wales.",
        "payment_terms": "Invoices are payable within 30 days of receipt.",
        "confidentiality": "Confidential information is protected for five years after termination.",
        "service_levels": "The service will be available 99.9% of the time each calendar month.",
        "insurance": "The supplier maintains professional indemnity insurance of at least one million.",
        "subcontracting": "The supplier may not subcontract without prior written consent.",
    }
    return texts[clause]


def build_contract_text(index: int, drop: set[str] | None = None, uncertain: set[str] | None = None) -> str:
    """Synthetic contract text: [Page n] markers, numbered clause headings, and optional uncertain wording."""
    drop, uncertain = drop or set(), uncertain or set()
    lines = [f"SYNTHETIC SUPPLY AGREEMENT {index:03d}", "Contact: legal@example.com", ""]
    page = 1
    for n, spec in enumerate(CLAUSE_TYPES, start=1):
        if n in (5, 9):
            page += 1
            lines.append(f"[Page {page}]")
        if spec["type"] in drop:
            continue
        body = _clause_text(spec["type"], index)
        if spec["type"] in uncertain:
            body = "Liability is subject to negotiation and [TBC] before signature."
        lines.append(f"{n}. {spec['heading']}. {body}")
    if not any(line.startswith("[Page") for line in lines):
        lines.insert(3, "[Page 1]")
    return "\n".join(lines) + "\n"


CONTRACTS = [
    {"id": "CON-3001", "supplier": SUPPLIERS[0], "title": "Cloud hosting agreement", "text": build_contract_text(1)},
    {"id": "CON-3002", "supplier": SUPPLIERS[1], "title": "Data analytics services", "text": build_contract_text(2, uncertain={"liability_cap"})},
]


def seed(store: Store) -> None:
    if store.get("org", ORG["id"]) is not None:
        return
    store.put("org", ORG)
    for clause in CLAUSE_TYPES:
        store.put("standard", clause)
    for contract in CONTRACTS:
        store.put("contract", {**contract, "org_id": ORG["id"], "status": "uploaded"})


def labelled_contracts(n: int) -> list[dict[str, Any]]:
    """n synthetic contracts with a known truth per clause type.

    Truth is the clause value when the clause is present and certain, and None when it is absent or
    deliberately ambiguous. Used to measure extraction F1 (see tests and the README).
    """
    out = []
    for i in range(1, n + 1):
        drop = {"termination_notice"} if i % 5 == 0 else set()
        drop |= {"insurance"} if i % 7 == 0 else set()
        uncertain = {"liability_cap"} if i % 4 == 0 else set()
        text = build_contract_text(i, drop=drop, uncertain=uncertain)
        truth = {}
        for spec in CLAUSE_TYPES:
            t = spec["type"]
            truth[t] = None if (t in drop or t in uncertain) else _clause_text(t, i)
        out.append({"id": f"LAB-{i:03d}", "text": text, "truth": truth})
    return out
