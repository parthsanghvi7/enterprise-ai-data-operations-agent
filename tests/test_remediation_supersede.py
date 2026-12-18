from unittest.mock import MagicMock

import pytest

import backend.database.remediation_approval_repository as repository


TEST_PROPOSAL_ID = 101
TEST_REVIEWER = "pytest-senior-approver"
UNAUTHORIZED_REVIEWER = "pytest-data-steward-reviewer"


def _mock_mapping_result(row):
    """Create a mock SQLAlchemy result supporting mappings().first()."""

    result = MagicMock()
    result.mappings.return_value.first.return_value = row

    return result


def _create_mock_database(
    proposal_status="DRAFT",
    reviewer_role="SENIOR_DATA_STEWARD",
    reviewer_active=True,
    proposal_creator="pytest-proposal-creator",
    updated_status="SUPERSEDED",
):
    """Create a mock database connection and configure SQL results."""

    db_engine = MagicMock()
    connection = MagicMock()

    db_engine.begin.return_value.__enter__.return_value = connection

    proposal = {
        "proposal_id": TEST_PROPOSAL_ID,
        "proposal_status": proposal_status,
        "created_by": proposal_creator,
    }

    approver = {
        "reviewer_reference": TEST_REVIEWER,
        "reviewer_role": reviewer_role,
        "is_active": reviewer_active,
    }

    updated_proposal = {
        **proposal,
        "proposal_status": updated_status,
    }

    def execute_side_effect(statement, parameters=None):
        if statement is repository.FETCH_PROPOSAL_FOR_UPDATE_QUERY:
            return _mock_mapping_result(proposal)

        if statement is repository.FETCH_APPROVER_FOR_UPDATE_QUERY:
            return _mock_mapping_result(approver)

        if statement is repository.UPDATE_PROPOSAL_STATUS_QUERY:
            return _mock_mapping_result(updated_proposal)

        if statement is repository.INSERT_PROPOSAL_AUDIT_QUERY:
            return MagicMock()

        raise AssertionError(
            f"Unexpected SQL query executed: {statement}"
        )

    connection.execute.side_effect = execute_side_effect

    return db_engine, connection


def test_senior_data_steward_can_supersede_draft_proposal():
    db_engine, connection = _create_mock_database()

    result = repository.supersede_remediation_proposal(
        proposal_id=TEST_PROPOSAL_ID,
        reviewer_reference=TEST_REVIEWER,
        supersede_notes="Testing successful proposal supersession.",
        db_engine=db_engine,
    )

    assert result["updated"] is True
    assert result["proposal"]["proposal_status"] == "SUPERSEDED"

    # Verify the proposal was updated using its original status.
    update_call = next(
        call
        for call in connection.execute.call_args_list
        if call.args[0] is repository.UPDATE_PROPOSAL_STATUS_QUERY
    )

    assert update_call.args[1]["expected_status"] == "DRAFT"
    assert update_call.args[1]["new_status"] == "SUPERSEDED"

    # Verify the audit event was recorded.
    audit_call = next(
        call
        for call in connection.execute.call_args_list
        if call.args[0] is repository.INSERT_PROPOSAL_AUDIT_QUERY
    )

    audit_parameters = audit_call.args[1]

    assert audit_parameters["event_type"] == "SUPERSEDED"
    assert audit_parameters["previous_status"] == "DRAFT"
    assert audit_parameters["new_status"] == "SUPERSEDED"
    assert audit_parameters["reviewer_reference"] == TEST_REVIEWER


def test_already_superseded_proposal_cannot_be_superseded_again():
    db_engine, connection = _create_mock_database(
        proposal_status="SUPERSEDED",
    )

    with pytest.raises(
        ValueError,
        match="cannot be superseded",
    ):
        repository.supersede_remediation_proposal(
            proposal_id=TEST_PROPOSAL_ID,
            reviewer_reference=TEST_REVIEWER,
            supersede_notes="Attempting a second supersession.",
            db_engine=db_engine,
        )

    # The reviewer must not be fetched after the proposal is rejected.
    assert not any(
        call.args[0] is repository.FETCH_APPROVER_FOR_UPDATE_QUERY
        for call in connection.execute.call_args_list
    )

    # No status update or audit event should be attempted.
    assert not any(
        call.args[0] is repository.UPDATE_PROPOSAL_STATUS_QUERY
        for call in connection.execute.call_args_list
    )

    assert not any(
        call.args[0] is repository.INSERT_PROPOSAL_AUDIT_QUERY
        for call in connection.execute.call_args_list
    )


def test_regular_data_steward_cannot_supersede_proposal():
    db_engine, connection = _create_mock_database(
        reviewer_role="DATA_STEWARD",
    )

    with pytest.raises(
        ValueError,
        match="Only SENIOR_DATA_STEWARD or MDM_ADMIN",
    ):
        repository.supersede_remediation_proposal(
            proposal_id=TEST_PROPOSAL_ID,
            reviewer_reference=UNAUTHORIZED_REVIEWER,
            supersede_notes="Testing insufficient reviewer permissions.",
            db_engine=db_engine,
        )

    assert not any(
        call.args[0] is repository.UPDATE_PROPOSAL_STATUS_QUERY
        for call in connection.execute.call_args_list
    )

    assert not any(
        call.args[0] is repository.INSERT_PROPOSAL_AUDIT_QUERY
        for call in connection.execute.call_args_list
    )


def test_inactive_senior_data_steward_cannot_supersede_proposal():
    db_engine, connection = _create_mock_database(
        reviewer_active=False,
    )

    with pytest.raises(
        ValueError,
        match="is inactive",
    ):
        repository.supersede_remediation_proposal(
            proposal_id=TEST_PROPOSAL_ID,
            reviewer_reference=TEST_REVIEWER,
            supersede_notes="Testing inactive reviewer protection.",
            db_engine=db_engine,
        )

    assert not any(
        call.args[0] is repository.UPDATE_PROPOSAL_STATUS_QUERY
        for call in connection.execute.call_args_list
    )

    assert not any(
        call.args[0] is repository.INSERT_PROPOSAL_AUDIT_QUERY
        for call in connection.execute.call_args_list
    )


def test_proposal_creator_cannot_supersede_own_proposal():
    db_engine, connection = _create_mock_database(
        proposal_creator=TEST_REVIEWER,
    )

    with pytest.raises(
        ValueError,
        match="creator cannot supersede their own proposal",
    ):
        repository.supersede_remediation_proposal(
            proposal_id=TEST_PROPOSAL_ID,
            reviewer_reference=TEST_REVIEWER,
            supersede_notes="Testing maker-checker separation.",
            db_engine=db_engine,
        )

    assert not any(
        call.args[0] is repository.UPDATE_PROPOSAL_STATUS_QUERY
        for call in connection.execute.call_args_list
    )

    assert not any(
        call.args[0] is repository.INSERT_PROPOSAL_AUDIT_QUERY
        for call in connection.execute.call_args_list
    )