"""Executable examples for the K1 HTTP boundary, without running ML evaluation."""

from copy import deepcopy
import csv
from datetime import datetime, timedelta
import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
import pytest
import yaml

from finance_ml.schema import (
    AnomalyBatchResult, FeedbackRecord, ForecastResult, TransactionRecord,
)


ROOT = Path(__file__).resolve().parents[1]
HTTP_METHODS = {"get", "post", "put", "patch", "delete"}


@pytest.fixture(scope="module")
def contract():
    return yaml.safe_load((ROOT / "contracts/openapi.yaml").read_text(encoding="utf-8"))


def validator(contract, schema):
    formats = FormatChecker()

    @formats.checks("date-time", raises=(ValueError, TypeError))
    def aware_datetime(value):
        if not isinstance(value, str):
            return True
        return datetime.fromisoformat(value.replace("Z", "+00:00")).utcoffset() is not None

    return Draft202012Validator(
        {**schema, "components": contract["components"]}, format_checker=formats,
    )


def walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child)


def test_all_local_references_resolve(contract):
    assert contract["openapi"] == "3.1.0"
    for node in walk(contract):
        if "$ref" not in node:
            continue
        assert node["$ref"].startswith("#/")
        resolved = contract
        for part in node["$ref"][2:].split("/"):
            resolved = resolved[part.replace("~1", "/").replace("~0", "~")]
        assert isinstance(resolved, dict)


def test_each_operation_declares_security_and_errors(contract):
    ids = []
    for path, item in contract["paths"].items():
        for method, operation in item.items():
            if method not in HTTP_METHODS:
                continue
            ids.append(operation["operationId"])
            is_public = path in {"/health", "/auth/login"}
            assert operation.get("security", contract["security"]) == (
                [] if is_public else [{"bearerAuth": []}]
            )
            if not is_public:
                assert "401" in operation["responses"]
            assert "500" in operation["responses"]
    assert len(ids) == len(set(ids))


def test_all_embedded_json_examples_validate(contract):
    checked = 0
    for node in walk(contract):
        if "schema" not in node:
            continue
        examples = [node["example"]] if "example" in node else []
        examples.extend(item["value"] for item in node.get("examples", {}).values())
        for example in examples:
            validator(contract, node["schema"]).validate(example)
            checked += 1
    assert checked >= 12


def test_ml_response_schemas_are_copied_from_existing_models(contract):
    for model in (ForecastResult, AnomalyBatchResult, FeedbackRecord):
        schema = model.model_json_schema()
        definitions = schema.pop("$defs", {})
        for name, definition in definitions.items():
            assert contract["components"]["schemas"][name] == definition
        for node in walk(schema):
            if "$ref" in node:
                node["$ref"] = node["$ref"].replace("#/$defs/", "#/components/schemas/")
        assert contract["components"]["schemas"][model.__name__] == schema


@pytest.mark.parametrize("filename,schema", [
    ("forecast_response_ok.json", "ForecastResult"),
    ("forecast_response_insufficient.json", "ForecastResult"),
    ("anomaly_response.json", "AnomalyBatchResult"),
])
def test_existing_ml_samples_remain_valid(contract, filename, schema):
    sample = json.loads((ROOT / "contracts/samples" / filename).read_text(encoding="utf-8"))
    validator(contract, {"$ref": f"#/components/schemas/{schema}"}).validate(sample)


@pytest.mark.parametrize("changes", [
    {"user_id": "another_user"}, {"amount_vnd": 0}, {"amount_vnd": -1},
    {"amount_vnd": 1.5}, {"amount_vnd": True},
    {"timestamp": "2026-11-29T12:00:00"},
    {"timestamp": "2026-13-29T12:00:00+07:00"}, {"type": "transfer"},
    {"transaction_id": ".."},
    {"category": "transfer", "is_internal_transfer": False},
    {"category": "food", "is_internal_transfer": True},
])
def test_invalid_transaction_requests_are_rejected_by_contract(contract, changes):
    sample = deepcopy(contract["components"]["examples"]["transactionCreate"]["value"])
    sample.update(changes)
    assert list(validator(contract, {"$ref": "#/components/schemas/TransactionCreate"}).iter_errors(sample))


def test_http_sample_maps_to_ml_without_losing_time_money_or_transfer(contract):
    sample = contract["components"]["examples"]["transactionCreate"]["value"]
    record = TransactionRecord.model_validate({**sample, "user_id": "user_001"})
    assert record.amount_vnd == sample["amount_vnd"]
    assert record.timestamp.utcoffset() == timedelta(hours=7)
    assert record.type == sample["type"]
    assert record.is_internal_transfer is False
    with (ROOT / "contracts/samples/http_transactions_valid.csv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 4
    assert sum(row["is_internal_transfer"] == "true" for row in rows) == 1
    for row in rows:
        TransactionRecord.model_validate({**row, "user_id": "user_001"})
    business_rows = [row for row in rows if row["is_internal_transfer"] == "false"]
    income = sum(int(row["amount_vnd"]) for row in business_rows if row["type"] == "income")
    expense = sum(int(row["amount_vnd"]) for row in business_rows if row["type"] == "expense")
    assert (income, expense, income - expense) == (8_000_000, 750_000, 7_250_000)


def test_atomic_import_error_and_feedback_owner_boundary(contract):
    sample = contract["components"]["examples"]["csvRejected"]["value"]
    assert sample["accepted"] == 0 and sample["errors"]
    feedback = {"is_confirmed_anomaly": True, "model_version": "v1.0.0",
                "transaction_fingerprint": "a" * 64}
    validate = validator(contract, {"$ref": "#/components/schemas/FeedbackInput"})
    validate.validate(feedback)
    for field in ("user_id", "transaction_id", "created_at"):
        assert list(validate.iter_errors({**feedback, field: "forged"}))


@pytest.mark.parametrize("schema", ["TransactionCreate", "TransactionPatch"])
def test_timestamp_precision_is_checked_on_the_original_string(contract, schema):
    sample = deepcopy(contract["components"]["examples"]["transactionCreate"]["value"])
    if schema == "TransactionPatch":
        sample = {"timestamp": sample["timestamp"]}
    check = validator(contract, {"$ref": f"#/components/schemas/{schema}"})
    for fraction in ("", ".1", ".123456"):
        check.validate({**sample, "timestamp": f"2026-08-21T12:00:00{fraction}+07:00"})
    for fraction in (".1234561", ".1234560"):
        assert list(check.iter_errors({
            **sample, "timestamp": f"2026-08-21T12:00:00{fraction}+07:00",
        }))
    for offset in ("+00:60", "+07:99", "+24:00"):
        assert list(check.iter_errors({**sample, "timestamp": f"2026-08-21T12:00:00{offset}"}))


def test_feedback_requires_snapshot_fingerprint_and_declares_stale_error(contract):
    schema = contract["components"]["schemas"]["FeedbackInput"]
    assert "transaction_fingerprint" in schema["required"]
    check = validator(contract, schema)
    base = {"is_confirmed_anomaly": True, "model_version": "v1.0.0"}
    assert list(check.iter_errors(base))
    check.validate({**base, "transaction_fingerprint": "a" * 64})
    for fingerprint in ("a" * 63, "A" * 64, "g" * 64):
        assert list(check.iter_errors({**base, "transaction_fingerprint": fingerprint}))
    headers = contract["paths"]["/anomalies"]["get"]["responses"]["200"]["headers"]
    assert headers["Transaction-Fingerprint"]["schema"]["pattern"] == "^[0-9a-f]{64}$"
    response = contract["paths"]["/anomalies/{transaction_id}/feedback"]["post"]["responses"]["409"]
    assert response["$ref"] == "#/components/responses/FeedbackConflict"


def test_login_failures_have_separate_errors_and_retry_after(contract):
    responses = contract["paths"]["/auth/login"]["post"]["responses"]
    assert responses["401"]["$ref"] == "#/components/responses/InvalidCredentials"
    rate_limit = contract["components"]["responses"]["LoginRateLimited"]
    assert responses["429"]["$ref"] == "#/components/responses/LoginRateLimited"
    assert rate_limit["headers"]["Retry-After"]["schema"]["minimum"] == 1
    invalid = contract["components"]["responses"]["InvalidCredentials"]
    assert invalid["content"]["application/json"]["example"]["error"]["code"] == "INVALID_CREDENTIALS"
    session = contract["components"]["responses"]["Error401"]
    assert session["content"]["application/json"]["example"]["error"]["code"] == "UNAUTHENTICATED"


def test_user_declares_nullable_demo_context(contract):
    schema = contract["components"]["schemas"]["User"]
    assert "demo_context" in schema["required"]
    check = validator(contract, schema)
    check.validate({"user_id": "user_001", "tracking_window": None, "demo_context": None})
    check.validate({
        "user_id": "user_001",
        "tracking_window": {"start_date": "2026-01-01", "end_date": "2026-08-21"},
        "demo_context": {
            "dataset_id": "k1_synthetic_three_users", "dataset_version": "1.0.0",
            "forecast_as_of_date": "2026-08-21",
        },
    })


def test_single_alert_example_header_matches_its_snapshot(contract):
    from scripts.http_contract_reference import transaction_fingerprint

    response = contract["paths"]["/anomalies"]["get"]["responses"]["200"]
    example = response["content"]["application/json"]["examples"]["singleAlert"]["value"]
    assert example["total_evaluated"] == example["flagged_count"] == len(example["items"]) == 1
    item = example["items"][0]
    fingerprint = transaction_fingerprint({
        **item, "type": "expense", "amount_vnd": int(item["amount_vnd"]),
    })
    assert response["headers"]["Transaction-Fingerprint"]["example"] == fingerprint
    request = contract["paths"]["/anomalies/{transaction_id}/feedback"]["post"]["requestBody"]
    assert request["content"]["application/json"]["example"]["transaction_fingerprint"] == fingerprint


def test_csv_precision_example_rejects_the_whole_file(contract):
    sample = contract["components"]["examples"]["csvTimestampRejected"]["value"]
    validator(contract, {"$ref": "#/components/schemas/CsvImportResult"}).validate(sample)
    assert sample["accepted"] == 0
    assert sample["errors"][0]["line"] == 3
    assert sample["errors"][0]["field"] == "timestamp"
    assert set(contract["components"]["schemas"]["FeedbackRecord"]["properties"]) == {
        "transaction_id", "user_id", "is_confirmed_anomaly", "model_version", "created_at",
    }
