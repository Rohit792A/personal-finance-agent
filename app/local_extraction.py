"""Bounded local structured extraction with validation before any ledger write."""
import json
import math

import config
from exceptions import ExtractionError
from models import ReceiptData, StatementData
from ollama_model import OllamaError, OllamaModel
from telemetry.tracer import model_call_span


def request(prompt, schema, source):
    try:
        with model_call_span(f"ollama.{source}", config.OLLAMA_MODEL, source) as call:
            response = OllamaModel().generate_content(prompt, generation_config={
                "response_schema": schema.model_json_schema(),
            })
            call.record(response)
        return json.loads(response.text)
    except (OllamaError, ValueError) as error:
        raise ExtractionError(f"Local extraction could not read the document: {error}") from error


def rows(prompt, source, expected_at_least=0):
    result = request(prompt, StatementData, source)
    transactions = result.get("transactions") if isinstance(result, dict) else None
    if not isinstance(transactions, list) or len(transactions) < expected_at_least:
        raise ExtractionError("The local reader missed some rows. Review the source before importing.")
    for row in transactions:
        require_review(row)
    return transactions


def require_review(row):
    if not isinstance(row, dict):
        raise ExtractionError("The local reader returned an invalid transaction.")
    amount = row.get("amount")
    if (isinstance(amount, bool) or not isinstance(amount, (int, float))
            or not math.isfinite(amount) or amount <= 0):
        raise ExtractionError("The local reader returned an invalid transaction amount.")
    if row.get("type", "EXPENSE") not in {"EXPENSE", "INCOME", "TRANSFER"}:
        raise ExtractionError("The local reader returned an invalid transaction type.")
    row["confidence"] = 0
    row["requires_human_review"] = True
