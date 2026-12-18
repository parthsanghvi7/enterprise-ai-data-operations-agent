import pytest

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from backend.database.connection import engine
from backend.database.remediation_repository import (
    create_remediation_proposal,
    get_remediation_proposal,
)
from backend.database.remediation_approval_repository import (
    submit_remediation_proposal,
    approve_remediation_proposal,
)
from backend.database.remediation_execution_repository import (
    execute_remediation_proposal,
)
from backend.investigation.patient_repository import (
    fetch_candidate_patient_records,
)
from tests.remediation_test_helpers import (
    create_test_review_case,
    cleanup_test_review_case,
)


TEST_CREATOR = "pytest-execution-creator"
TEST_APPROVER = "pytest-execution-approver"
TEST_EXECUTOR = "pytest-execution-actor"


# ============================================================
# TEST FIXTURES AND DATABASE HELPERS
# ============================================================

def register_test_approver():
    """Register a dedicated senior data steward for execution tests."""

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
                    'SENIOR_DATA_STEWARD',
                    TRUE
                )
                ON CONFLICT (reviewer_reference)
                DO UPDATE SET
                    reviewer_role = EXCLUDED.reviewer_role,
                    is_active = EXCLUDED.is_active
            """),
            {
                "reviewer_reference": TEST_APPROVER,
                "display_name": TEST_APPROVER,
            },
        )


@pytest.fixture
def execution_context(request):
    """
    Factory for isolated remediation proposals.

    Each invocation creates a dedicated patient pair and proposal.
    By default, the proposal is submitted and approved.
    """

    def create(approved=True):
        review_case = create_test_review_case(engine)

        # Register cleanup immediately after creating the review case.
        request.addfinalizer(
            lambda review_case=review_case: cleanup_test_review_case(
                engine,
                review_case,
            )
        )

        identity_a = {
            "source_system_id": review_case[
                "patient_a_source_system_id"
            ],
            "source_patient_id": review_case[
                "patient_a_source_patient_id"
            ],
        }

        identity_b = {
            "source_system_id": review_case[
                "patient_b_source_system_id"
            ],
            "source_patient_id": review_case[
                "patient_b_source_patient_id"
            ],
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

        proposal_result = create_remediation_proposal(
            review_case_id=review_case["review_case_id"],
            survivor_identity=identity_a,
            created_by=TEST_CREATOR,
            proposal_version=1,
            db_engine=engine,
        )

        proposal = proposal_result["proposal"]

        if approved:
            register_test_approver()

            submit_remediation_proposal(
                proposal_id=proposal["proposal_id"],
                submitted_by=TEST_CREATOR,
                submission_notes="Submit execution integration test proposal.",
                db_engine=engine,
            )

            approve_remediation_proposal(
                proposal_id=proposal["proposal_id"],
                reviewer_reference=TEST_APPROVER,
                decision_notes="Approve execution integration test proposal.",
                db_engine=engine,
            )

            proposal = get_remediation_proposal(
                proposal["proposal_id"],
                db_engine=engine,
            )

        return {
            "review_case": review_case,
            "proposal": proposal,
            "candidate": candidate,
            "identity_a": identity_a,
            "identity_b": identity_b,
            "patient_a_before": patient_a_before,
            "patient_b_before": patient_b_before,
        }

    return create


def get_execution_audit(proposal_id):
    with engine.connect() as connection:
        row = connection.execute(
            text("""
                SELECT *
                FROM remediation_execution_audit
                WHERE proposal_id = :proposal_id
            """),
            {"proposal_id": proposal_id},
        ).mappings().first()

    return dict(row) if row else None


def get_identity_mappings(proposal_id):
    with engine.connect() as connection:
        rows = connection.execute(
            text("""
                SELECT *
                FROM patient_identity_cross_references
                WHERE proposal_id = :proposal_id
                ORDER BY relationship_type
            """),
            {"proposal_id": proposal_id},
        ).mappings().all()

    return [dict(row) for row in rows]


def get_proposal_status(proposal_id):
    with engine.connect() as connection:
        return connection.execute(
            text("""
                SELECT proposal_status
                FROM remediation_proposals
                WHERE proposal_id = :proposal_id
            """),
            {"proposal_id": proposal_id},
        ).scalar_one()


def get_patient_records(candidate):
    return fetch_candidate_patient_records(
        candidate,
        db_engine=engine,
    )


# ============================================================
# SUCCESSFUL EXECUTION
# ============================================================

def test_successful_execution_updates_only_the_survivor(
    execution_context,
):
    context = execution_context()

    proposal_id = context["proposal"]["proposal_id"]

    result = execute_remediation_proposal(
        proposal_id=proposal_id,
        actor_reference=TEST_EXECUTOR,
        db_engine=engine,
    )

    assert result["success"] is True
    assert result["proposal_status"] == "EXECUTED"
    assert result["survivor_identity"] == (
        context["identity_a"]["source_system_id"],
        context["identity_a"]["source_patient_id"],
    )

    patient_a_after, patient_b_after = get_patient_records(
        context["candidate"]
    )

    # The survivor must contain the approved golden-record values.
    golden_record = context["proposal"]["proposed_golden_record"]

    for field, expected_value in golden_record.items():
        actual_value = patient_a_after[field]

        if field == "date_of_birth" and expected_value is not None:
            expected_value = str(expected_value)
            actual_value = actual_value.isoformat()

        assert actual_value == expected_value

    # The non-survivor must remain completely unchanged.
    assert patient_b_after == context["patient_b_before"]

    # Only the survivor's golden-record fields may change.
    assert patient_a_after["source_system_id"] == (
        context["patient_a_before"]["source_system_id"]
    )
    assert patient_a_after["source_patient_id"] == (
        context["patient_a_before"]["source_patient_id"]
    )

    assert get_proposal_status(proposal_id) == "EXECUTED"


def test_execution_creates_golden_and_alias_mappings(
    execution_context,
):
    context = execution_context()

    proposal_id = context["proposal"]["proposal_id"]

    execute_remediation_proposal(
        proposal_id=proposal_id,
        actor_reference=TEST_EXECUTOR,
        db_engine=engine,
    )

    mappings = get_identity_mappings(proposal_id)

    assert len(mappings) == 2

    golden_mapping = next(
        mapping
        for mapping in mappings
        if mapping["relationship_type"] == "GOLDEN"
    )

    alias_mapping = next(
        mapping
        for mapping in mappings
        if mapping["relationship_type"] == "ALIAS"
    )

    survivor = context["identity_a"]
    non_survivor = context["identity_b"]

    assert golden_mapping["source_system_id"] == (
        survivor["source_system_id"]
    )
    assert golden_mapping["source_patient_id"] == (
        survivor["source_patient_id"]
    )
    assert golden_mapping["golden_source_system_id"] == (
        survivor["source_system_id"]
    )
    assert golden_mapping["golden_source_patient_id"] == (
        survivor["source_patient_id"]
    )

    assert alias_mapping["source_system_id"] == (
        non_survivor["source_system_id"]
    )
    assert alias_mapping["source_patient_id"] == (
        non_survivor["source_patient_id"]
    )
    assert alias_mapping["golden_source_system_id"] == (
        survivor["source_system_id"]
    )
    assert alias_mapping["golden_source_patient_id"] == (
        survivor["source_patient_id"]
    )

    assert all(
        mapping["proposal_id"] == proposal_id
        for mapping in mappings
    )


def test_execution_creates_audit_with_before_and_after_snapshots(
    execution_context,
):
    context = execution_context()

    proposal_id = context["proposal"]["proposal_id"]

    result = execute_remediation_proposal(
        proposal_id=proposal_id,
        actor_reference=TEST_EXECUTOR,
        db_engine=engine,
    )

    audit = get_execution_audit(proposal_id)

    assert audit is not None
    assert audit["execution_audit_id"] == result["execution_audit_id"]
    assert audit["actor_reference"] == TEST_EXECUTOR

    assert audit["patient_a_before_snapshot"] == (
        context["proposal"]["patient_a_snapshot"]
    )
    assert audit["patient_b_before_snapshot"] == (
        context["proposal"]["patient_b_snapshot"]
    )

    assert audit["applied_golden_record"] == (
        context["proposal"]["proposed_golden_record"]
    )

    assert len(audit["cross_reference_records"]) == 2

    assert audit["survivor_after_snapshot"]["source_system_id"] == (
        context["identity_a"]["source_system_id"]
    )
    assert audit["survivor_after_snapshot"]["source_patient_id"] == (
        context["identity_a"]["source_patient_id"]
    )


# ============================================================
# EXECUTION SAFETY VALIDATIONS
# ============================================================

def test_non_approved_proposal_cannot_be_executed(
    execution_context,
):
    context = execution_context(approved=False)

    proposal_id = context["proposal"]["proposal_id"]

    with pytest.raises(
        ValueError,
        match="Only APPROVED remediation proposals",
    ):
        execute_remediation_proposal(
            proposal_id=proposal_id,
            actor_reference=TEST_EXECUTOR,
            db_engine=engine,
        )

    assert get_proposal_status(proposal_id) == "DRAFT"
    assert get_identity_mappings(proposal_id) == []
    assert get_execution_audit(proposal_id) is None

    patient_a_after, patient_b_after = get_patient_records(
        context["candidate"]
    )

    assert patient_a_after == context["patient_a_before"]
    assert patient_b_after == context["patient_b_before"]


def test_changed_patient_snapshot_prevents_execution(
    execution_context,
):
    context = execution_context()

    proposal_id = context["proposal"]["proposal_id"]

    # Change the non-survivor after the proposal was approved.
    with engine.begin() as connection:
        connection.execute(
            text("""
                UPDATE patient_records
                SET last_name = 'ChangedAfterApproval'
                WHERE source_system_id = :source_system_id
                  AND source_patient_id = :source_patient_id
            """),
            context["identity_b"],
        )

    with pytest.raises(
        ValueError,
        match="Patient B has changed",
    ):
        execute_remediation_proposal(
            proposal_id=proposal_id,
            actor_reference=TEST_EXECUTOR,
            db_engine=engine,
        )

    assert get_proposal_status(proposal_id) == "APPROVED"
    assert get_identity_mappings(proposal_id) == []
    assert get_execution_audit(proposal_id) is None

    patient_a_after, patient_b_after = get_patient_records(
        context["candidate"]
    )

    # Execution itself must not have changed either patient.
    assert patient_a_after == context["patient_a_before"]
    assert patient_b_after["last_name"] == "ChangedAfterApproval"


def test_existing_identity_mapping_prevents_execution(
    execution_context,
):
    context = execution_context()

    proposal_id = context["proposal"]["proposal_id"]
    identity_a = context["identity_a"]

    # Create a valid existing GOLDEN self-reference for patient A.
    with engine.begin() as connection:
        connection.execute(
            text("""
                INSERT INTO patient_identity_cross_references (
                    source_system_id,
                    source_patient_id,
                    golden_source_system_id,
                    golden_source_patient_id,
                    proposal_id,
                    relationship_type,
                    created_by
                )
                VALUES (
                    :source_system_id,
                    :source_patient_id,
                    :golden_source_system_id,
                    :golden_source_patient_id,
                    :proposal_id,
                    'GOLDEN',
                    :created_by
                )
            """),
            {
                "source_system_id": identity_a["source_system_id"],
                "source_patient_id": identity_a["source_patient_id"],
                "golden_source_system_id": identity_a["source_system_id"],
                "golden_source_patient_id": identity_a["source_patient_id"],
                "proposal_id": proposal_id,
                "created_by": TEST_EXECUTOR,
            },
        )

    with pytest.raises(
        ValueError,
        match="already have an identity",
    ):
        execute_remediation_proposal(
            proposal_id=proposal_id,
            actor_reference=TEST_EXECUTOR,
            db_engine=engine,
        )

    assert get_proposal_status(proposal_id) == "APPROVED"
    assert get_execution_audit(proposal_id) is None

    # The pre-existing mapping remains, and no second mapping is added.
    mappings = get_identity_mappings(proposal_id)
    assert len(mappings) == 1
    assert mappings[0]["relationship_type"] == "GOLDEN"

    patient_a_after, patient_b_after = get_patient_records(
        context["candidate"]
    )

    assert patient_a_after == context["patient_a_before"]
    assert patient_b_after == context["patient_b_before"]


def test_executed_proposal_cannot_execute_twice(
    execution_context,
):
    context = execution_context()

    proposal_id = context["proposal"]["proposal_id"]

    first_result = execute_remediation_proposal(
        proposal_id=proposal_id,
        actor_reference=TEST_EXECUTOR,
        db_engine=engine,
    )

    patient_a_after_first, patient_b_after_first = get_patient_records(
        context["candidate"]
    )

    with pytest.raises(
        ValueError,
        match="Only APPROVED remediation proposals",
    ):
        execute_remediation_proposal(
            proposal_id=proposal_id,
            actor_reference=TEST_EXECUTOR,
            db_engine=engine,
        )

    patient_a_after_second, patient_b_after_second = get_patient_records(
        context["candidate"]
    )

    assert get_proposal_status(proposal_id) == "EXECUTED"

    assert patient_a_after_second == patient_a_after_first
    assert patient_b_after_second == patient_b_after_first

    assert len(get_identity_mappings(proposal_id)) == 2
    assert get_execution_audit(proposal_id) is not None

    assert get_execution_audit(proposal_id)["execution_audit_id"] == (
        first_result["execution_audit_id"]
    )


# ============================================================
# TRANSACTION ROLLBACK
# ============================================================

def test_execution_audit_failure_rolls_back_all_changes(
    execution_context,
):
    context = execution_context()

    proposal_id = context["proposal"]["proposal_id"]

    trigger_name = "pytest_fail_execution_audit_trigger"
    function_name = "pytest_fail_execution_audit_insert"

    # Force the execution-audit INSERT to fail.
    with engine.begin() as connection:
        connection.exec_driver_sql(f"""
            CREATE OR REPLACE FUNCTION {function_name}()
            RETURNS TRIGGER
            LANGUAGE plpgsql
            AS $$
            BEGIN
                RAISE EXCEPTION 'Forced execution audit failure';
            END;
            $$;
        """)

        connection.exec_driver_sql(f"""
            DROP TRIGGER IF EXISTS {trigger_name}
            ON remediation_execution_audit;
        """)

        connection.exec_driver_sql(f"""
            CREATE TRIGGER {trigger_name}
            BEFORE INSERT ON remediation_execution_audit
            FOR EACH ROW
            EXECUTE FUNCTION {function_name}();
        """)

    try:
        with pytest.raises(SQLAlchemyError):
            execute_remediation_proposal(
                proposal_id=proposal_id,
                actor_reference=TEST_EXECUTOR,
                db_engine=engine,
            )

        # The transaction must roll back the survivor update.
        patient_a_after, patient_b_after = get_patient_records(
            context["candidate"]
        )

        assert patient_a_after == context["patient_a_before"]
        assert patient_b_after == context["patient_b_before"]

        # The proposal must remain approved.
        assert get_proposal_status(proposal_id) == "APPROVED"

        # No identity mappings or execution audit may remain.
        assert get_identity_mappings(proposal_id) == []
        assert get_execution_audit(proposal_id) is None

    finally:
        with engine.begin() as connection:
            connection.exec_driver_sql(f"""
                DROP TRIGGER IF EXISTS {trigger_name}
                ON remediation_execution_audit;
            """)

            connection.exec_driver_sql(f"""
                DROP FUNCTION IF EXISTS {function_name}();
            """)


# ============================================================
# INPUT VALIDATION
# ============================================================

@pytest.mark.parametrize(
    "invalid_proposal_id",
    [0, -1, True, "1", None],
)
def test_invalid_proposal_ids_are_rejected(invalid_proposal_id):
    with pytest.raises(ValueError):
        execute_remediation_proposal(
            proposal_id=invalid_proposal_id,
            actor_reference=TEST_EXECUTOR,
            db_engine=engine,
        )


@pytest.mark.parametrize(
    "invalid_actor_reference",
    ["", "   ", None, 123],
)
def test_invalid_actor_references_are_rejected(
    invalid_actor_reference,
):
    with pytest.raises(ValueError):
        execute_remediation_proposal(
            proposal_id=1,
            actor_reference=invalid_actor_reference,
            db_engine=engine,
        )


def test_missing_proposal_cannot_be_executed():
    with pytest.raises(LookupError):
        execute_remediation_proposal(
            proposal_id=999999999,
            actor_reference=TEST_EXECUTOR,
            db_engine=engine,
        )