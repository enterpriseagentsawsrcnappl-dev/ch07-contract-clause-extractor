"""Model adapter. The extractor asks the model for a fixed JSON schema, one contract at a time.

OfflineModel is deterministic: it reads the numbered clause headings (rules, no model call) and
returns the same schema. BedrockModel calls Bedrock Converse with the schema and returns the model's
token usage for the cost log. Not used in tests. Guardrails are applied only when a guardrail id is set.
"""

from __future__ import annotations

import json
import re
from typing import Any, Protocol

from app.config import Settings

CLAUSE_TYPES = ("term", "renewal", "termination_notice", "liability_cap", "indemnity", "data_protection",
                "governing_law", "payment_terms", "confidentiality", "service_levels", "insurance", "subcontracting")
HEADING_RE = re.compile(r"^(\d+)\.\s+([^.]+)\.\s+(.*)$")
PAGE_RE = re.compile(r"^\[Page (\d+)\]$")
UNCERTAIN_RE = re.compile(r"\b(TBC|subject to negotiation|to be agreed|may or may not)\b", re.IGNORECASE)
HEADING_TO_TYPE = {"term": "term", "renewal": "renewal", "termination notice": "termination_notice",
                   "liability cap": "liability_cap", "indemnity": "indemnity", "data protection": "data_protection",
                   "governing law": "governing_law", "payment terms": "payment_terms", "confidentiality": "confidentiality",
                   "service levels": "service_levels", "insurance": "insurance", "subcontracting": "subcontracting"}


class ExtractionModel(Protocol):
    name: str

    def extract(self, text: str) -> tuple[dict[str, dict[str, Any]], dict[str, int]]: ...


class OfflineModel:
    name = "offline-heading-rules-v1"

    def extract(self, text: str) -> tuple[dict[str, dict[str, Any]], dict[str, int]]:
        page = 1
        found: dict[str, dict[str, Any]] = {}
        for line in text.splitlines():
            marker = PAGE_RE.match(line.strip())
            if marker:
                page = int(marker.group(1))
                continue
            match = HEADING_RE.match(line.strip())
            if not match:
                continue
            clause_type = HEADING_TO_TYPE.get(match.group(2).strip().lower())
            if clause_type is None or clause_type in found:
                continue
            value = match.group(3).strip()
            uncertain = bool(UNCERTAIN_RE.search(value))
            found[clause_type] = {"value": None if uncertain else value, "page": page, "uncertain": uncertain,
                                  "source_text": value}
        usage = {"input_tokens": max(1, len(text) // 4), "output_tokens": max(1, len(json.dumps(found)) // 4)}
        return found, usage


class BedrockModel:
    """Extracts with a Bedrock model and a fixed JSON schema. Not used in tests."""

    name = "bedrock"

    def __init__(self, settings: Settings) -> None:
        import boto3

        self._client = boto3.client("bedrock-runtime", region_name=settings.aws_region)
        self._model_id = settings.bedrock_model_id
        self._guardrail = settings.guardrail_id

    def extract(self, text: str) -> tuple[dict[str, dict[str, Any]], dict[str, int]]:
        prompt = ("Extract these clause types from the contract: " + ", ".join(CLAUSE_TYPES) + ". Reply only with JSON: "
                  '{"<type>": {"value": string or null, "page": int, "uncertain": bool}}. Set uncertain true and value null '
                  "when the wording is ambiguous. Never guess.\n\n" + text)
        kwargs: dict[str, Any] = {}
        if self._guardrail:
            kwargs["guardrailConfig"] = {"guardrailIdentifier": self._guardrail, "guardrailVersion": "DRAFT"}
        resp = self._client.converse(modelId=self._model_id, messages=[{"role": "user", "content": [{"text": prompt}]}],
                                     inferenceConfig={"maxTokens": 1200, "temperature": 0}, **kwargs)
        data = json.loads(resp["output"]["message"]["content"][0]["text"])
        usage = resp.get("usage", {})
        return data, {"input_tokens": usage.get("inputTokens", 0), "output_tokens": usage.get("outputTokens", 0)}


def build_model(settings: Settings) -> ExtractionModel:
    return BedrockModel(settings) if settings.model_provider == "bedrock" else OfflineModel()
