from datetime import datetime, timezone
from decimal import Decimal

import pytest

import backend.tools.review_queue_tools as review_queue_tools


def test_list_pending_review_cases_returns_cases(monkeypatch):
    expected_cases = [
        {
            "review_case_id": 12,
            "review_status": "PENDING_REVIEW",
            "match_score": 0.95,
            "created_at": "2026-12-18T10:00:00+00:00",
            "patient_a": {
                "source_system_id": 1,
                "source_patient_id": "S1-00012",
            },
        }
    ]

    monkeypatch.setattr(
        review_queue_tools,
        "get_pending_review_cases",
        lambda limit: expected_cases,
    )

    result = review_queue_tools.list_pending_review_cases(limit=25)

    assert result == {
        "count": 1,
        "cases": expected_cases,
    }


def test_list_pending_review_cases_uses_default_limit(monkeypatch):
    received_limits = []

    def fake_get_pending_review_cases(limit):
        received_limits.append(limit)
        return []

    monkeypatch.setattr(
        review_queue_tools,
        "get_pending_review_cases",
        fake_get_pending_review_cases,
    )

    result = review_queue_tools.list_pending_review_cases()

    assert received_limits == [50]
    assert result == {
        "count": 0,
        "cases": [],
    }


def test_list_pending_review_cases_converts_database_values(monkeypatch):
    database_cases = [
        {
            "review_case_id": 15,
            "match_score": Decimal("0.9500"),
            "created_at": datetime(
                2026, 12, 18, 10, 30,
                tzinfo=timezone.utc,
            ),
            "investigation_report": {
                "patient_a": {
                    "source_patient_id": "S1-00015",
                },
                "evidence": [
                    {"feature": "name", "score": Decimal("1.0")},
                ],
            },
        }
    ]

    monkeypatch.setattr(
        review_queue_tools,
        "get_pending_review_cases",
        lambda limit: database_cases,
    )

    result = review_queue_tools.list_pending_review_cases()

    case = result["cases"][0]

    assert case["match_score"] == 0.95
    assert case["created_at"] == "2026-12-18T10:30:00+00:00"
    assert case["investigation_report"]["evidence"][0]["score"] == 1.0


def test_list_pending_review_cases_propagates_repository_errors(monkeypatch):
    def raise_database_error(limit):
        raise RuntimeError("Database connection failed")

    monkeypatch.setattr(
        review_queue_tools,
        "get_pending_review_cases",
        raise_database_error,
    )

    with pytest.raises(
        RuntimeError,
        match="Database connection failed",
    ):
        review_queue_tools.list_pending_review_cases()
