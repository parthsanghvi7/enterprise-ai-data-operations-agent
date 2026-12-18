import uuid

import pytest
from sqlalchemy import text

from backend.database.connection import engine
from backend.database.review_queue_repository import (
    get_review_case,
    record_review_decision,
)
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
from backend.workflows.duplicate_review_workflow import (
    run_duplicate_review_workflow,
)


def _create_matching_patient_pair():
    """Create two isolated, cross-source synthetic patients for this test."""

    suffix = uuid.uuid4().hex[:12]
    patient_a_id = f"LIFECYCLE-A-{suffix}"
    patient_b_id = f"LIFECYCLE-B-{suffix}"

    phone_number = f"9{int(suffix, 16) % 1_000_000_000:09d}"
    shared_email = f"lifecycle-{suffix}@example.test"

    with engine.begin() as connection:
        source_systems = connection.execute(
            text("""
                SELECT source_system_id
                FROM source_systems
                WHERE source_system_id IN (1, 2)
            """)
        ).scalars().all()

        if set(source_systems) != {1, 2}:
            raise RuntimeError(
                "Required source systems 1 and 2 do not both exist."
            )

        insert_query = text("""
            INSERT INTO patient_records (
                source_system_id,
                source_patient_id,
                first_name,
                middle_name,
                last_name,
                date_of_birth,
                gender,
                phone,
                email,
                address,
                city,
                state,
                postal_code
            )
            VALUES (
                :source_system_id,
                :source_patient_id,
                'Lifecycle',
                'Integration',
                'Patient',
                '1985-06-15',
                'Female',
                :phone,
                :email,
                :address,
                :city,
                'Maharashtra',
                '400001'
            )
        """)

        # Patient A is the intended survivor. Its phone and address are
        # missing, so the approved golden record should populate them.
        connection.execute(
            insert_query,
            {
                "source_system_id": 1,
                "source_patient_id": patient_a_id,
                "phone": None,
                "email": shared_email,
                "address": None,
                "city": "Mumbai",
            },
        )

        # Patient B supplies the missing values. The matching fields
        # (name, DOB, gender, email) are deliberately identical.
        connection.execute(
            insert_query,
            {
                "source_system_id": 2,
                "source_patient_id": patient_b_id,
                "phone": phone_number,
                "email": shared_email,
                "address": "22 Lifecycle Test Road",
                "city": "Pune",
            },
        )

    return {
        "patient_a": {
            "source_system_id": 1,
            "source_patient_id": patient_a_id,
        },
        "patient_b": {
            "source_system_id": 2,
            "source_patient_id": patient_b_id,
        },
        "approver_reference": f"lifecycle-approver-{suffix}",
        "maker_reference": f"lifecycle-maker-{suffix}",
    }


def _fetch_patient_pair(identity_a, identity_b):
    """Fetch both exact source-qualified patient records."""

    with engine.connect() as connection:
        rows = connection.execute(
            text("""
                SELECT *
                FROM patient_records
                WHERE
                    (
                        source_system_id = :source_a
                        AND source_patient_id = :patient_a
                    )
                    OR
                    (
                        source_system_id = :source_b
                        AND source_patient_id = :patient_b
                    )
                ORDER BY source_system_id, source_patient_id
            """),
            {
                "source_a": identity_a["source_system_id"],
                "patient_a": identity_a["source_patient_id"],
                "source_b": identity_b["source_system_id"],
                "patient_b": identity_b["source_patient_id"],
            },
        ).mappings().all()

    records_by_identity = {
        (
            row["source_system_id"],
            row["source_patient_id"],
        ): dict(row)
        for row in rows
    }

    key_a = (
        identity_a["source_system_id"],
        identity_a["source_patient_id"],
    )
    key_b = (
        identity_b["source_system_id"],
        identity_b["source_patient_id"],
    )

    if key_a not in records_by_identity or key_b not in records_by_identity:
        raise LookupError("Could not retrieve both lifecycle test patients.")

    return records_by_identity[key_a], records_by_identity[key_b]


def _register_test_approver(reviewer_reference):
    """Register a unique, active senior data steward for this test."""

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
            """),
            {
                "reviewer_reference": reviewer_reference,
                "display_name": reviewer_reference,
            },
        )


def _cleanup_lifecycle_test(test_data):
    """
    Delete only this test's workflow data and dedicated patient records.

    Child records are deleted before parent records to respect foreign keys.
    """

    identity_a = test_data["patient_a"]
    identity_b = test_data["patient_b"]

    parameters = {
        "source_a": identity_a["source_system_id"],
        "patient_a": identity_a["source_patient_id"],
        "source_b": identity_b["source_system_id"],
        "patient_b": identity_b["source_patient_id"],
        "approver_reference": test_data["approver_reference"],
    }

    pair_case_ids = """
        SELECT review_case_id
        FROM duplicate_review_cases
        WHERE
            (
                patient_a_source_system_id = :source_a
                AND patient_a_source_patient_id = :patient_a
                AND patient_b_source_system_id = :source_b
                AND patient_b_source_patient_id = :patient_b
            )
            OR
            (
                patient_a_source_system_id = :source_b
                AND patient_a_source_patient_id = :patient_b
                AND patient_b_source_system_id = :source_a
                AND patient_b_source_patient_id = :patient_a
            )
    """

    with engine.begin() as connection:
        # Execution audit and identity mappings depend on proposals.
        connection.execute(
            text(f"""
                DELETE FROM remediation_execution_audit
                WHERE proposal_id IN (
                    SELECT proposal_id
                    FROM remediation_proposals
                    WHERE review_case_id IN ({pair_case_ids})
                )
            """),
            parameters,
        )

        connection.execute(
            text(f"""
                DELETE FROM patient_identity_cross_references
                WHERE proposal_id IN (
                    SELECT proposal_id
                    FROM remediation_proposals
                    WHERE review_case_id IN ({pair_case_ids})
                )
            """),
            parameters,
        )

        # Proposal audit records must be removed before proposals and
        # before the dedicated approver is deleted.
        connection.execute(
            text(f"""
                DELETE FROM remediation_proposal_audit
                WHERE proposal_id IN (
                    SELECT proposal_id
                    FROM remediation_proposals
                    WHERE review_case_id IN ({pair_case_ids})
                )
            """),
            parameters,
        )

        connection.execute(
            text(f"""
                DELETE FROM remediation_proposals
                WHERE review_case_id IN ({pair_case_ids})
            """),
            parameters,
        )

        connection.execute(
            text(f"""
                DELETE FROM duplicate_review_audit
                WHERE review_case_id IN ({pair_case_ids})
            """),
            parameters,
        )

        connection.execute(
            text(f"""
                DELETE FROM duplicate_review_cases
                WHERE review_case_id IN ({pair_case_ids})
            """),
            parameters,
        )

        # Delete only the two unique patient IDs created by this test.
        connection.execute(
            text("""
                DELETE FROM patient_records
                WHERE
                    (
                        source_system_id = :source_a
                        AND source_patient_id = :patient_a
                    )
                    OR
                    (
                        source_system_id = :source_b
                        AND source_patient_id = :patient_b
                    )
            """),
            parameters,
        )

        connection.execute(
            text("""
                DELETE FROM remediation_approvers
                WHERE reviewer_reference = :approver_reference
            """),
            parameters,
        )


def test_complete_remediation_lifecycle():
    """
    Validate duplicate review, proposal, approval, execution,
    identity resolution, and duplicate suppression end to end.
    """

    test_data = _create_matching_patient_pair()
    review_case_id = None

    try:
        identity_a = test_data["patient_a"]
        identity_b = test_data["patient_b"]

        # ------------------------------------------------------------
        # 1. Capture the original patient records.
        # ------------------------------------------------------------

        patient_a_before, patient_b_before = _fetch_patient_pair(
            identity_a,
            identity_b,
        )

        original_records = [
            patient_a_before,
            patient_b_before,
        ]

        assert patient_a_before["phone"] is None
        assert patient_a_before["address"] is None
        assert patient_b_before["phone"]
        assert patient_b_before["address"]

        # ------------------------------------------------------------
        # 2. Run the real duplicate-review workflow.
        # ------------------------------------------------------------

        workflow_result = run_duplicate_review_workflow(
            records=original_records,
            reviewer_reference="lifecycle-intake-reviewer",
        )

        assert workflow_result["success"] is True
        assert workflow_result["suppressed"] is False
        assert workflow_result["case_created"] is True
        assert workflow_result["patient_records_modified"] is False

        review_case = workflow_result["review_case"]
        review_case_id = review_case["review_case_id"]

        assert review_case["review_status"] == "PENDING_REVIEW"

        # ------------------------------------------------------------
        # 3. Human reviewer confirms the duplicate.
        # ------------------------------------------------------------

        review_decision = record_review_decision(
            review_case_id=review_case_id,
            decision="CONFIRMED_DUPLICATE",
            reviewer_reference="lifecycle-human-reviewer",
            decision_notes="Confirmed for lifecycle integration testing.",
            db_engine=engine,
        )

        assert (
            review_decision["review_case"]["review_status"]
            == "CONFIRMED_DUPLICATE"
        )
        assert (
            review_decision["audit_event"]["new_status"]
            == "CONFIRMED_DUPLICATE"
        )

        # The review decision must not change patient data.
        patient_a_after_review, patient_b_after_review = (
            _fetch_patient_pair(identity_a, identity_b)
        )

        assert patient_a_after_review == patient_a_before
        assert patient_b_after_review == patient_b_before

        # ------------------------------------------------------------
        # 4. Create a draft golden-record proposal.
        # ------------------------------------------------------------

        proposal_result = create_remediation_proposal(
            review_case_id=review_case_id,
            survivor_identity=identity_a,
            created_by=test_data["maker_reference"],
            proposal_version=1,
            db_engine=engine,
        )

        assert proposal_result["created"] is True

        proposal = proposal_result["proposal"]
        proposal_id = proposal["proposal_id"]

        assert proposal["proposal_status"] == "DRAFT"
        assert proposal["survivor_source_system_id"] == (
            identity_a["source_system_id"]
        )
        assert proposal["survivor_source_patient_id"] == (
            identity_a["source_patient_id"]
        )

        # The proposal should fill the survivor's missing fields
        # using the non-survivor's available values.
        proposed_golden_record = proposal["proposed_golden_record"]

        assert proposed_golden_record["phone"] == patient_b_before["phone"]
        assert proposed_golden_record["address"] == (
            patient_b_before["address"]
        )

        # Proposal creation must not modify either patient.
        patient_a_after_proposal, patient_b_after_proposal = (
            _fetch_patient_pair(identity_a, identity_b)
        )

        assert patient_a_after_proposal == patient_a_before
        assert patient_b_after_proposal == patient_b_before

        # ------------------------------------------------------------
        # 5. Submit the proposal for independent approval.
        # ------------------------------------------------------------

        submission_result = submit_remediation_proposal(
            proposal_id=proposal_id,
            submitted_by=test_data["maker_reference"],
            submission_notes="Submitting lifecycle test proposal.",
            db_engine=engine,
        )

        assert (
            submission_result["proposal"]["proposal_status"]
            == "PENDING_APPROVAL"
        )
        assert (
            submission_result["audit_event"]["event_type"]
            == "SUBMITTED_FOR_APPROVAL"
        )

        # ------------------------------------------------------------
        # 6. Register a different reviewer and approve the proposal.
        # ------------------------------------------------------------

        _register_test_approver(test_data["approver_reference"])

        approval_result = approve_remediation_proposal(
            proposal_id=proposal_id,
            reviewer_reference=test_data["approver_reference"],
            decision_notes="Approved by independent lifecycle test reviewer.",
            db_engine=engine,
        )

        assert approval_result["proposal"]["proposal_status"] == "APPROVED"
        assert approval_result["audit_event"]["event_type"] == "APPROVED"
        assert (
            approval_result["audit_event"]["actor_reference"]
            == test_data["approver_reference"]
        )
        assert (
            test_data["approver_reference"]
            != test_data["maker_reference"]
        )

        # Approval must not modify either patient.
        patient_a_after_approval, patient_b_after_approval = (
            _fetch_patient_pair(identity_a, identity_b)
        )

        assert patient_a_after_approval == patient_a_before
        assert patient_b_after_approval == patient_b_before

        # ------------------------------------------------------------
        # 7. Execute the approved remediation.
        # ------------------------------------------------------------

        execution_result = execute_remediation_proposal(
            proposal_id=proposal_id,
            actor_reference="lifecycle-remediation-executor",
            db_engine=engine,
        )

        assert execution_result["success"] is True
        assert execution_result["proposal_id"] == proposal_id

        executed_proposal = get_remediation_proposal(
            proposal_id,
            db_engine=engine,
        )

        assert executed_proposal["proposal_status"] == "EXECUTED"

        # ------------------------------------------------------------
        # 8. Verify survivor update and non-survivor preservation.
        # ------------------------------------------------------------

        patient_a_after_execution, patient_b_after_execution = (
            _fetch_patient_pair(identity_a, identity_b)
        )

        assert patient_a_after_execution["phone"] == (
            proposed_golden_record["phone"]
        )
        assert patient_a_after_execution["address"] == (
            proposed_golden_record["address"]
        )

        # The non-survivor must remain exactly as it was before execution.
        assert patient_b_after_execution == patient_b_before

        # ------------------------------------------------------------
        # 9. Verify GOLDEN and ALIAS identity cross-references.
        # ------------------------------------------------------------

        with engine.connect() as connection:
            mapping_rows = connection.execute(
                text("""
                    SELECT *
                    FROM patient_identity_cross_references
                    WHERE proposal_id = :proposal_id
                    ORDER BY relationship_type
                """),
                {"proposal_id": proposal_id},
            ).mappings().all()

            execution_audit = connection.execute(
                text("""
                    SELECT *
                    FROM remediation_execution_audit
                    WHERE proposal_id = :proposal_id
                """),
                {"proposal_id": proposal_id},
            ).mappings().one()

        mappings = [dict(row) for row in mapping_rows]
        assert len(mappings) == 2

        mappings_by_type = {
            row["relationship_type"]: row
            for row in mappings
        }

        golden_mapping = mappings_by_type["GOLDEN"]
        alias_mapping = mappings_by_type["ALIAS"]

        assert (
            golden_mapping["source_system_id"],
            golden_mapping["source_patient_id"],
        ) == (
            identity_a["source_system_id"],
            identity_a["source_patient_id"],
        )

        assert (
            golden_mapping["golden_source_system_id"],
            golden_mapping["golden_source_patient_id"],
        ) == (
            identity_a["source_system_id"],
            identity_a["source_patient_id"],
        )

        assert (
            alias_mapping["source_system_id"],
            alias_mapping["source_patient_id"],
        ) == (
            identity_b["source_system_id"],
            identity_b["source_patient_id"],
        )

        assert (
            alias_mapping["golden_source_system_id"],
            alias_mapping["golden_source_patient_id"],
        ) == (
            identity_a["source_system_id"],
            identity_a["source_patient_id"],
        )

        assert execution_audit["proposal_id"] == proposal_id
        assert execution_audit["actor_reference"] == (
            "lifecycle-remediation-executor"
        )
        assert execution_audit["patient_b_before_snapshot"]["phone"] == (
            str(patient_b_before["phone"])
        )

        # ------------------------------------------------------------
        # 10. Verify the resolved pair is not reopened as a duplicate.
        # ------------------------------------------------------------

        case_before_repeat = get_review_case(
            review_case_id,
            db_engine=engine,
        )

        repeated_workflow_result = run_duplicate_review_workflow(
            records=original_records,
            reviewer_reference="lifecycle-intake-reviewer",
        )

        assert repeated_workflow_result["success"] is True
        assert repeated_workflow_result["suppressed"] is True
        assert repeated_workflow_result["case_created"] is False
        assert repeated_workflow_result["review_case"] is None
        assert "same canonical patient" in (
            repeated_workflow_result["suppression_reason"]
        )

        case_after_repeat = get_review_case(
            review_case_id,
            db_engine=engine,
        )

        assert case_after_repeat["review_status"] == (
            case_before_repeat["review_status"]
        )

        # The workflow must not have modified either patient during
        # this post-execution duplicate-detection attempt.
        patient_a_final, patient_b_final = _fetch_patient_pair(
            identity_a,
            identity_b,
        )

        assert patient_a_final == patient_a_after_execution
        assert patient_b_final == patient_b_before

    finally:
        _cleanup_lifecycle_test(test_data)