import pytest

from sqlalchemy import text

from backend.database.connection import engine
from backend.database.remediation_repository import (
    create_remediation_proposal,
    get_remediation_proposal,
)
from backend.database.remediation_approval_repository import (
    submit_remediation_proposal,
    approve_remediation_proposal,
    reject_remediation_proposal,
)
from backend.investigation.patient_repository import (
    fetch_candidate_patient_records,
)
from tests.remediation_test_helpers import (
    create_test_review_case,
    cleanup_test_review_case,
)


TEST_CREATED_BY = "pytest-proposal-creator"
TEST_APPROVER = "pytest-senior-approver"
TEST_REJECTOR = "pytest-mdm-admin"


def register_test_approver(
    reviewer_reference,
    role="SENIOR_DATA_STEWARD",
    is_active=True,
):
    """Register or update a dedicated test approver."""

    query = text("""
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
    """)

    with engine.begin() as connection:
        connection.execute(
            query,
            {
                "reviewer_reference": reviewer_reference,
                "display_name": reviewer_reference,
                "reviewer_role": role,
                "is_active": is_active,
            },
        )


def get_audit_events(proposal_id):
    """Retrieve audit events in chronological order."""

    query = text("""
        SELECT *
        FROM remediation_proposal_audit
        WHERE proposal_id = :proposal_id
        ORDER BY audit_id
    """)

    with engine.connect() as connection:
        rows = connection.execute(
            query,
            {"proposal_id": proposal_id},
        ).mappings().all()

    return [dict(row) for row in rows]



@pytest.fixture(scope="module")
def approval_context():
    """
    Create an isolated DRAFT proposal for approval integration tests.

    The test data is retained throughout the module and cleaned up
    automatically when all tests in this module have finished.
    """

    review_case = create_test_review_case(engine)

    try:
        identity_a = {
            "source_system_id": review_case["patient_a_source_system_id"],
            "source_patient_id": review_case["patient_a_source_patient_id"],
        }

        identity_b = {
            "source_system_id": review_case["patient_b_source_system_id"],
            "source_patient_id": review_case["patient_b_source_patient_id"],
        }

        candidate = {
            "patient_a": identity_a,
            "patient_b": identity_b,
        }

        patient_a_before, patient_b_before = (
            fetch_candidate_patient_records(
                candidate,
                db_engine=engine,
            )
        )

        register_test_approver(TEST_APPROVER)
        register_test_approver(
            TEST_REJECTOR,
            role="MDM_ADMIN",
        )

        proposal_result = create_remediation_proposal(
            review_case_id=review_case["review_case_id"],
            survivor_identity=identity_a,
            created_by=TEST_CREATED_BY,
            proposal_version=1,
            db_engine=engine,
        )

        proposal = proposal_result["proposal"]

        assert proposal["proposal_status"] == "DRAFT"

        patient_a_after, patient_b_after = (
            fetch_candidate_patient_records(
                candidate,
                db_engine=engine,
            )
        )

        yield {
            "proposal_id": proposal["proposal_id"],
            "patient_a_before": patient_a_before,
            "patient_b_before": patient_b_before,
            "patient_a_after": patient_a_after,
            "patient_b_after": patient_b_after,
        }

    finally:
        cleanup_test_review_case(engine, review_case)



def test_proposal_submission(approval_context):
    proposal_id = approval_context["proposal_id"]

    result = submit_remediation_proposal(
        proposal_id=proposal_id,
        submitted_by=TEST_CREATED_BY,
        submission_notes="Submitting proposal for independent review.",
        db_engine=engine,
    )

    assert result["proposal"]["proposal_status"] == "PENDING_APPROVAL"

    audit = result["audit_event"]

    assert audit["event_type"] == "SUBMITTED_FOR_APPROVAL"
    assert audit["previous_status"] == "DRAFT"
    assert audit["new_status"] == "PENDING_APPROVAL"
    assert audit["actor_reference"] == TEST_CREATED_BY
    assert audit["reviewer_reference"] is None


def test_approved_proposal(approval_context):
    proposal_id = approval_context["proposal_id"]

    result = approve_remediation_proposal(
        proposal_id=proposal_id,
        reviewer_reference=TEST_APPROVER,
        decision_notes="Golden record proposal reviewed and approved.",
        db_engine=engine,
    )

    assert result["proposal"]["proposal_status"] == "APPROVED"

    audit = result["audit_event"]

    assert audit["event_type"] == "APPROVED"
    assert audit["previous_status"] == "PENDING_APPROVAL"
    assert audit["new_status"] == "APPROVED"
    assert audit["actor_reference"] == TEST_APPROVER
    assert audit["reviewer_reference"] == TEST_APPROVER
    assert audit["event_details"]["reviewer_role"] == (
        "SENIOR_DATA_STEWARD"
    )


def test_approval_audit_history(approval_context):
    events = get_audit_events(approval_context["proposal_id"])

    assert [event["event_type"] for event in events] == [
        "SUBMITTED_FOR_APPROVAL",
        "APPROVED",
    ]

    assert events[0]["previous_status"] == "DRAFT"
    assert events[0]["new_status"] == "PENDING_APPROVAL"

    assert events[1]["previous_status"] == "PENDING_APPROVAL"
    assert events[1]["new_status"] == "APPROVED"


def test_approved_proposal_cannot_be_rejected_again(approval_context):
    proposal_id = approval_context["proposal_id"]

    events_before = get_audit_events(proposal_id)

    with pytest.raises(
        ValueError,
        match="Only PENDING_APPROVAL proposals",
    ):
        reject_remediation_proposal(
            proposal_id=proposal_id,
            reviewer_reference=TEST_REJECTOR,
            decision_notes="Attempting an invalid second decision.",
            db_engine=engine,
        )

    events_after = get_audit_events(proposal_id)

    proposal = get_remediation_proposal(
        proposal_id,
        db_engine=engine,
    )

    assert proposal["proposal_status"] == "APPROVED"
    assert len(events_after) == len(events_before)


def test_approval_does_not_modify_patient_records(approval_context):
    proposal_id = approval_context["proposal_id"]

    proposal = get_remediation_proposal(
        proposal_id,
        db_engine=engine,
    )

    assert proposal["proposal_status"] == "APPROVED"

    assert (
        approval_context["patient_a_before"]
        == approval_context["patient_a_after"]
    )

    assert (
        approval_context["patient_b_before"]
        == approval_context["patient_b_after"]
    )