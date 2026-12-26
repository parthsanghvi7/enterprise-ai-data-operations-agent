from datetime import datetime, timezone
from decimal import Decimal

import pytest

import backend.tools.review_queue_tools as review_queue_tools


def test_list_pending_review_cases_returns_only_allowed_fields(
    monkeypatch,
):
    database_cases = [
        {
            "review_case_id": 12,
            "review_status": "PENDING_REVIEW",
            "match_score": 0.95,
            "classification": "STRONG",
            "evidence_coverage": 1.0,
            "blocking_rules": ["email"],
            "created_at": "2026-12-18T10:00:00+00:00",

            # These fields must never reach the agent.
            "patient_a_source_system_id": 1,
            "patient_a_source_patient_id": "S1-00012",
            "patient_b_source_system_id": 2,
            "patient_b_source_patient_id": "S2-00012",
            "investigation_report": {
                "patient_name": "Sensitive Patient Name",
            },
            "reviewer_reference": "reviewer-123",
            "reviewed_at": None,
            "decision_notes": "Internal reviewer notes",
            "updated_at": "2026-12-18T11:00:00+00:00",
        }
    ]

    monkeypatch.setattr(
        review_queue_tools,
        "get_pending_review_cases",
        lambda limit: database_cases,
    )

    result = review_queue_tools.list_pending_review_cases(limit=25)

    assert result == {
        "count": 1,
        "cases": [
            {
                "review_case_id": 12,
                "review_status": "PENDING_REVIEW",
                "match_score": 0.95,
                "classification": "STRONG",
                "evidence_coverage": 1.0,
                "blocking_rules": ["email"],
                "created_at": "2026-12-18T10:00:00+00:00",
            }
        ],
    }

    returned_case = result["cases"][0]

    assert set(returned_case) == set(
        review_queue_tools.AGENT_REVIEW_CASE_FIELDS
    )

    assert "Sensitive Patient Name" not in str(result)
    assert "S1-00012" not in str(result)
    assert "S2-00012" not in str(result)
    assert "Internal reviewer notes" not in str(result)
    assert "reviewer-123" not in str(result)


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


def test_list_pending_review_cases_converts_database_values(
    monkeypatch,
):
    database_cases = [
        {
            "review_case_id": 15,
            "match_score": Decimal("0.9500"),
            "classification": "STRONG",
            "evidence_coverage": Decimal("1.0000"),
            "blocking_rules": {
                "rules": ["email", "phone"],
                "confidence": Decimal("0.9500"),
            },
            "review_status": "PENDING_REVIEW",
            "created_at": datetime(
                2026, 12, 18, 10, 30,
                tzinfo=timezone.utc,
            ),

            # This nested information must be excluded,
            # even though it contains JSON-compatible values.
            "investigation_report": {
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

    assert case == {
        "review_case_id": 15,
        "match_score": 0.95,
        "classification": "STRONG",
        "evidence_coverage": 1.0,
        "blocking_rules": {
            "rules": ["email", "phone"],
            "confidence": 0.95,
        },
        "review_status": "PENDING_REVIEW",
        "created_at": "2026-12-18T10:30:00+00:00",
    }

    assert "investigation_report" not in case


def test_project_review_case_excludes_unapproved_fields():
    database_case = {
        "review_case_id": 20,
        "review_status": "PENDING_REVIEW",
        "match_score": 0.85,
        "classification": "POSSIBLE",
        "evidence_coverage": 0.75,
        "blocking_rules": ["name_dob"],
        "created_at": datetime(
            2026, 12, 18, 10, 30,
            tzinfo=timezone.utc,
        ),
        "patient_identifier": "S1-00020",
        "decision_notes": "Confidential notes",
    }

    result = review_queue_tools._project_review_case_for_agent(
        database_case
    )

    assert set(result) == set(
        review_queue_tools.AGENT_REVIEW_CASE_FIELDS
    )

    assert result["review_case_id"] == 20
    assert "patient_identifier" not in result
    assert "decision_notes" not in result


def test_list_pending_review_cases_propagates_repository_errors(
    monkeypatch,
):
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