import pytest
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from backend.database.connection import engine
from backend.database.remediation_repository import create_remediation_proposal
from backend.database.remediation_approval_repository import (
    approve_remediation_proposal,
    reject_remediation_proposal,
    submit_remediation_proposal,
)
from tests.remediation_test_helpers import (
    create_test_review_case,
    cleanup_test_review_case,
)


TEST_CREATOR = "pytest-validation-creator"




@pytest.fixture
def fresh_proposal(request):
    """
    Provide a factory for creating isolated DRAFT proposals.

    Every proposal receives its own review case and patient pair.
    Each created case is registered for automatic test teardown.
    """

    def create(created_by: str = TEST_CREATOR) -> dict:

        review_case = create_test_review_case(engine)

        # Register cleanup immediately, even if proposal creation fails.
        request.addfinalizer(
            lambda review_case=review_case: cleanup_test_review_case(
                engine,
                review_case,
            )
        )

        result = create_remediation_proposal(
            review_case_id=review_case["review_case_id"],
            survivor_identity={
                "source_system_id": (
                    review_case["patient_a_source_system_id"]
                ),
                "source_patient_id": (
                    review_case["patient_a_source_patient_id"]
                ),
            },
            created_by=created_by,
            proposal_version=1,
            db_engine=engine,
        )

        proposal = result["proposal"]

        if proposal["proposal_status"] != "DRAFT":
            raise RuntimeError(
                "A newly created test proposal should be DRAFT."
            )

        return proposal

    return create




def register_approver(
    reviewer_reference: str,
    reviewer_role: str = "SENIOR_DATA_STEWARD",
    is_active: bool = True,
) -> None:
    with engine.begin() as connection:
        connection.execute(
            text("""
                INSERT INTO remediation_approvers (
                    reviewer_reference,
                    display_name,
                    reviewer_role,
                    is_active
                )
                VALUES (
                    :reviewer_reference,
                    :display_name,
                    :reviewer_role,
                    :is_active
                )
                ON CONFLICT (reviewer_reference)
                DO UPDATE SET
                    display_name = EXCLUDED.display_name,
                    reviewer_role = EXCLUDED.reviewer_role,
                    is_active = EXCLUDED.is_active
            """),
            {
                "reviewer_reference": reviewer_reference,
                "display_name": reviewer_reference,
                "reviewer_role": reviewer_role,
                "is_active": is_active,
            },
        )


def get_proposal_status(proposal_id: int) -> str:
    with engine.connect() as connection:
        return connection.execute(
            text("""
                SELECT proposal_status
                FROM remediation_proposals
                WHERE proposal_id = :proposal_id
            """),
            {"proposal_id": proposal_id},
        ).scalar_one()


def get_proposal_audit_count(proposal_id: int) -> int:
    with engine.connect() as connection:
        return connection.execute(
            text("""
                SELECT COUNT(*)
                FROM remediation_proposal_audit
                WHERE proposal_id = :proposal_id
            """),
            {"proposal_id": proposal_id},
        ).scalar_one()


@pytest.mark.parametrize(
    "reviewer_reference, reviewer_role, is_active, register_reviewer",
    [
        ("pytest-unregistered-reviewer", "SENIOR_DATA_STEWARD", True, False),
        ("pytest-inactive-reviewer", "SENIOR_DATA_STEWARD", False, True),
        ("pytest-data-steward-reviewer", "DATA_STEWARD", True, True),
    ],
)
def test_ineligible_reviewers_cannot_approve(
    fresh_proposal,
    reviewer_reference,
    reviewer_role,
    is_active,
    register_reviewer,
):
    proposal = fresh_proposal()
    submit_remediation_proposal(
        proposal_id=proposal["proposal_id"],
        submitted_by=TEST_CREATOR,
        submission_notes="Submit for reviewer eligibility test.",
        db_engine=engine,
    )

    if register_reviewer:
        register_approver(
            reviewer_reference=reviewer_reference,
            reviewer_role=reviewer_role,
            is_active=is_active,
        )

    with pytest.raises(PermissionError):
        approve_remediation_proposal(
            proposal_id=proposal["proposal_id"],
            reviewer_reference=reviewer_reference,
            decision_notes="Attempted approval by an ineligible reviewer.",
            db_engine=engine,
        )

    assert get_proposal_status(proposal["proposal_id"]) == "PENDING_APPROVAL"
    assert get_proposal_audit_count(proposal["proposal_id"]) == 1


def test_proposal_creator_cannot_approve_own_proposal(fresh_proposal):
    creator_reference = "pytest-self-approval-creator"
    proposal = fresh_proposal(created_by=creator_reference)

    register_approver(
        reviewer_reference=creator_reference,
        reviewer_role="SENIOR_DATA_STEWARD",
        is_active=True,
    )

    submit_remediation_proposal(
        proposal_id=proposal["proposal_id"],
        submitted_by=creator_reference,
        submission_notes="Submit proposal for maker-checker test.",
        db_engine=engine,
    )

    with pytest.raises(PermissionError):
        approve_remediation_proposal(
            proposal_id=proposal["proposal_id"],
            reviewer_reference=creator_reference,
            decision_notes="Creator attempts to approve their own proposal.",
            db_engine=engine,
        )

    assert get_proposal_status(proposal["proposal_id"]) == "PENDING_APPROVAL"
    assert get_proposal_audit_count(proposal["proposal_id"]) == 1


def test_missing_proposal_cannot_be_submitted():
    with pytest.raises(LookupError):
        submit_remediation_proposal(
            proposal_id=999999999,
            submitted_by="pytest-missing-proposal-user",
            submission_notes="This proposal does not exist.",
            db_engine=engine,
        )


def test_draft_proposal_cannot_be_approved_before_submission(fresh_proposal):
    reviewer_reference = "pytest-draft-approval-reviewer"
    register_approver(
        reviewer_reference=reviewer_reference,
        reviewer_role="SENIOR_DATA_STEWARD",
        is_active=True,
    )

    proposal = fresh_proposal()

    with pytest.raises(ValueError, match="Only PENDING_APPROVAL proposals"):
        approve_remediation_proposal(
            proposal_id=proposal["proposal_id"],
            reviewer_reference=reviewer_reference,
            decision_notes="Attempt to approve a DRAFT proposal.",
            db_engine=engine,
        )

    assert get_proposal_status(proposal["proposal_id"]) == "DRAFT"
    assert get_proposal_audit_count(proposal["proposal_id"]) == 0


def test_successful_rejection_and_terminal_state_protection(fresh_proposal):
    reviewer_reference = "pytest-rejection-reviewer"
    register_approver(
        reviewer_reference=reviewer_reference,
        reviewer_role="MDM_ADMIN",
        is_active=True,
    )

    proposal = fresh_proposal()

    submit_remediation_proposal(
        proposal_id=proposal["proposal_id"],
        submitted_by=TEST_CREATOR,
        submission_notes="Submit proposal for rejection test.",
        db_engine=engine,
    )

    result = reject_remediation_proposal(
        proposal_id=proposal["proposal_id"],
        reviewer_reference=reviewer_reference,
        decision_notes="Rejecting this proposal for validation testing.",
        db_engine=engine,
    )

    assert result["proposal"]["proposal_status"] == "REJECTED"
    assert result["audit_event"]["event_type"] == "REJECTED"
    assert result["audit_event"]["previous_status"] == "PENDING_APPROVAL"
    assert result["audit_event"]["new_status"] == "REJECTED"

    audit_count_after_rejection = get_proposal_audit_count(
        proposal["proposal_id"]
    )

    with pytest.raises(ValueError, match="Only PENDING_APPROVAL proposals"):
        approve_remediation_proposal(
            proposal_id=proposal["proposal_id"],
            reviewer_reference=reviewer_reference,
            decision_notes="Attempt to approve an already rejected proposal.",
            db_engine=engine,
        )

    assert get_proposal_status(proposal["proposal_id"]) == "REJECTED"
    assert (
        get_proposal_audit_count(proposal["proposal_id"])
        == audit_count_after_rejection
    )


@pytest.mark.parametrize("invalid_proposal_id", [0, -1, True, "1", None])
def test_invalid_proposal_ids_are_rejected(invalid_proposal_id):
    with pytest.raises(ValueError):
        submit_remediation_proposal(
            proposal_id=invalid_proposal_id,
            submitted_by=TEST_CREATOR,
            db_engine=engine,
        )


@pytest.mark.parametrize(
    "reviewer_reference, decision_notes",
    [
        ("", "Valid decision notes."),
        ("   ", "Valid decision notes."),
        ("pytest-valid-reviewer", ""),
        ("pytest-valid-reviewer", "   "),
    ],
)
def test_empty_reviewer_reference_or_decision_notes_are_rejected(
    reviewer_reference,
    decision_notes,
):
    with pytest.raises(ValueError):
        approve_remediation_proposal(
            proposal_id=1,
            reviewer_reference=reviewer_reference,
            decision_notes=decision_notes,
            db_engine=engine,
        )


def test_audit_failure_rolls_back_proposal_submission(fresh_proposal):
    """
    Force the audit insert to fail and verify the status update is rolled back.

    The trigger only fails for the unique event-notes marker used below.
    It is removed in the finally block.
    """
    proposal = fresh_proposal()

    trigger_name = "pytest_fail_remediation_audit_trigger"
    function_name = "pytest_fail_remediation_audit_insert"

    with engine.begin() as connection:
        connection.exec_driver_sql(f"""
            CREATE OR REPLACE FUNCTION {function_name}()
            RETURNS TRIGGER
            LANGUAGE plpgsql
            AS $$
            BEGIN
                IF NEW.event_notes = 'FORCE_AUDIT_FAILURE' THEN
                    RAISE EXCEPTION 'Forced audit insertion failure';
                END IF;

                RETURN NEW;
            END;
            $$;
        """)

        connection.exec_driver_sql(f"""
            DROP TRIGGER IF EXISTS {trigger_name}
            ON remediation_proposal_audit;
        """)

        connection.exec_driver_sql(f"""
            CREATE TRIGGER {trigger_name}
            BEFORE INSERT ON remediation_proposal_audit
            FOR EACH ROW
            EXECUTE FUNCTION {function_name}();
        """)

    try:
        with pytest.raises(SQLAlchemyError):
            submit_remediation_proposal(
                proposal_id=proposal["proposal_id"],
                submitted_by=TEST_CREATOR,
                submission_notes="FORCE_AUDIT_FAILURE",
                db_engine=engine,
            )

        assert get_proposal_status(proposal["proposal_id"]) == "DRAFT"
        assert get_proposal_audit_count(proposal["proposal_id"]) == 0

    finally:
        with engine.begin() as connection:
            connection.exec_driver_sql(f"""
                DROP TRIGGER IF EXISTS {trigger_name}
                ON remediation_proposal_audit;
            """)
            connection.exec_driver_sql(f"""
                DROP FUNCTION IF EXISTS {function_name}();
            """)