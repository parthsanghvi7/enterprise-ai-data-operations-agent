import json

import pytest

from backend.database.connection import engine
from backend.database.remediation_repository import (
    create_remediation_proposal,
    get_remediation_proposal,
)
from backend.database.review_queue_repository import get_review_case
from backend.investigation.patient_repository import (
    fetch_candidate_patient_records,
)
from backend.remediation.golden_record import GOLDEN_RECORD_FIELDS


TEST_REVIEW_CASE_ID = 1
TEST_PROPOSAL_VERSION = 9999
TEST_CREATED_BY = "pytest-remediation-repository"


def _to_json_compatible(value):
    """Convert dates and timestamps to the same representation as JSONB."""

    def json_default(item):
        if hasattr(item, "isoformat"):
            return item.isoformat()

        raise TypeError(
            f"Object of type {type(item).__name__} is not JSON serializable."
        )

    return json.loads(
        json.dumps(value, default=json_default, allow_nan=False)
    )


@pytest.fixture(scope="module")
def proposal_context():
    """
    Create or retrieve a test proposal for the existing confirmed case.

    The proposal is intentionally retained in the database so repeated
    test runs can verify idempotency.
    """

    review_case = get_review_case(
        TEST_REVIEW_CASE_ID,
        db_engine=engine,
    )

    assert review_case["review_status"] == "CONFIRMED_DUPLICATE", (
        "Test review case must have CONFIRMED_DUPLICATE status."
    )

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

    patient_a_before, patient_b_before = fetch_candidate_patient_records(
        candidate,
        db_engine=engine,
    )

    result = create_remediation_proposal(
        review_case_id=TEST_REVIEW_CASE_ID,
        survivor_identity=identity_a,
        created_by=TEST_CREATED_BY,
        proposal_version=TEST_PROPOSAL_VERSION,
        db_engine=engine,
    )

    patient_a_after, patient_b_after = fetch_candidate_patient_records(
        candidate,
        db_engine=engine,
    )

    return {
        "review_case": review_case,
        "identity_a": identity_a,
        "identity_b": identity_b,
        "patient_a_before": patient_a_before,
        "patient_b_before": patient_b_before,
        "patient_a_after": patient_a_after,
        "patient_b_after": patient_b_after,
        "result": result,
    }


def test_existing_remediation_proposal_is_retrieved(proposal_context):
    result = proposal_context["result"]
    proposal = result["proposal"]

    # Version 9999 already exists as proposal 1.
    # It was superseded during our lifecycle cleanup.
    assert result["created"] is False

    assert proposal["proposal_id"] == 1
    assert proposal["review_case_id"] == TEST_REVIEW_CASE_ID
    assert proposal["proposal_version"] == TEST_PROPOSAL_VERSION
    assert proposal["proposal_status"] == "SUPERSEDED"

    assert proposal["survivor_source_system_id"] == (
        proposal_context["identity_a"]["source_system_id"]
    )
    assert proposal["survivor_source_patient_id"] == (
        proposal_context["identity_a"]["source_patient_id"]
    )

    assert isinstance(proposal["patient_a_snapshot"], dict)
    assert isinstance(proposal["patient_b_snapshot"], dict)
    assert isinstance(proposal["proposed_golden_record"], dict)
    assert isinstance(proposal["field_provenance"], dict)

    assert set(proposal["proposed_golden_record"]) == set(
        GOLDEN_RECORD_FIELDS
    )

    provenance = proposal["field_provenance"]

    assert "fields" in provenance
    assert "conflict_fields" in provenance
    assert "requires_human_review" in provenance

    assert isinstance(provenance["fields"], dict)
    assert isinstance(provenance["conflict_fields"], list)
    assert isinstance(provenance["requires_human_review"], bool)


def test_repeated_request_is_idempotent(proposal_context):
    identity_a = proposal_context["identity_a"]

    first_proposal = proposal_context["result"]["proposal"]

    repeated_result = create_remediation_proposal(
        review_case_id=TEST_REVIEW_CASE_ID,
        survivor_identity=identity_a,
        created_by=TEST_CREATED_BY,
        proposal_version=TEST_PROPOSAL_VERSION,
        db_engine=engine,
    )

    assert repeated_result["created"] is False

    assert repeated_result["proposal"]["proposal_id"] == (
        first_proposal["proposal_id"]
    )


def test_different_survivor_is_rejected(proposal_context):
    identity_b = proposal_context["identity_b"]

    with pytest.raises(
        ValueError,
        match="different survivor",
    ):
        create_remediation_proposal(
            review_case_id=TEST_REVIEW_CASE_ID,
            survivor_identity=identity_b,
            created_by=TEST_CREATED_BY,
            proposal_version=TEST_PROPOSAL_VERSION,
            db_engine=engine,
        )


def test_proposal_can_be_retrieved(proposal_context):
    proposal_id = proposal_context["result"]["proposal"]["proposal_id"]

    retrieved = get_remediation_proposal(
        proposal_id,
        db_engine=engine,
    )

    assert retrieved["proposal_id"] == proposal_id
    assert retrieved["review_case_id"] == TEST_REVIEW_CASE_ID
    assert retrieved["proposal_version"] == TEST_PROPOSAL_VERSION


def test_original_patient_records_remain_unchanged(proposal_context):
    patient_a_before = proposal_context["patient_a_before"]
    patient_b_before = proposal_context["patient_b_before"]

    patient_a_after = proposal_context["patient_a_after"]
    patient_b_after = proposal_context["patient_b_after"]

    # Verify that the live database records were not modified.
    assert _to_json_compatible(patient_a_before) == (
        _to_json_compatible(patient_a_after)
    )

    assert _to_json_compatible(patient_b_before) == (
        _to_json_compatible(patient_b_after)
    )

    proposal = proposal_context["result"]["proposal"]

    # Verify that the stored snapshots represent the original records.
    assert proposal["patient_a_snapshot"] == (
        _to_json_compatible(patient_a_before)
    )

    assert proposal["patient_b_snapshot"] == (
        _to_json_compatible(patient_b_before)
    )



def test_new_proposal_rejected_when_active_proposal_exists(
    proposal_context,
):
    identity_a = proposal_context["identity_a"]

    with pytest.raises(
        ValueError,
        match="An active remediation proposal already exists",
    ):
        create_remediation_proposal(
            review_case_id=TEST_REVIEW_CASE_ID,
            survivor_identity=identity_a,
            created_by=TEST_CREATED_BY,
            proposal_version=10023,
            db_engine=engine,
        )