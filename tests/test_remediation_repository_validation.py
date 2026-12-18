from unittest.mock import MagicMock

import pytest

from backend.database.remediation_repository import (
    create_remediation_proposal,
)


def create_mock_engine(review_case):
    """Create a mock engine that returns a supplied review-case result."""

    connection = MagicMock()

    result = MagicMock()
    result.mappings.return_value.first.return_value = review_case

    connection.execute.return_value = result

    transaction = MagicMock()
    transaction.__enter__.return_value = connection

    mock_engine = MagicMock()
    mock_engine.begin.return_value = transaction

    return mock_engine, connection


def test_pending_review_case_cannot_create_proposal():
    review_case = {
        "review_case_id": 100,
        "review_status": "PENDING_REVIEW",
        "patient_a_source_system_id": 1,
        "patient_a_source_patient_id": "S1-TEST001",
        "patient_b_source_system_id": 2,
        "patient_b_source_patient_id": "S2-TEST001",
    }

    mock_engine, connection = create_mock_engine(review_case)

    with pytest.raises(
        ValueError,
        match="CONFIRMED_DUPLICATE",
    ):
        create_remediation_proposal(
            review_case_id=100,
            survivor_identity={
                "source_system_id": 1,
                "source_patient_id": "S1-TEST001",
            },
            created_by="pytest",
            db_engine=mock_engine,
        )

    # Only the review case lookup should have been executed.
    assert connection.execute.call_count == 1


def test_nonexistent_review_case_cannot_create_proposal():
    mock_engine, connection = create_mock_engine(None)

    with pytest.raises(
        LookupError,
        match="does not exist",
    ):
        create_remediation_proposal(
            review_case_id=999999,
            survivor_identity={
                "source_system_id": 1,
                "source_patient_id": "S1-TEST001",
            },
            created_by="pytest",
            db_engine=mock_engine,
        )

    assert connection.execute.call_count == 1


def test_invalid_survivor_identity_is_rejected_before_database_access():
    mock_engine, _ = create_mock_engine(None)

    with pytest.raises(
        ValueError,
        match="positive integer",
    ):
        create_remediation_proposal(
            review_case_id=100,
            survivor_identity={
                "source_system_id": True,
                "source_patient_id": "S1-TEST001",
            },
            created_by="pytest",
            db_engine=mock_engine,
        )

    # Invalid input should be rejected before opening a transaction.
    mock_engine.begin.assert_not_called()