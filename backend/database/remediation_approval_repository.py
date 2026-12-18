import json

from sqlalchemy import text

from backend.database.connection import engine


# ============================================================
# SQL QUERIES
# ============================================================

FETCH_PROPOSAL_FOR_UPDATE_QUERY = text("""
    SELECT *
    FROM remediation_proposals
    WHERE proposal_id = :proposal_id
    FOR UPDATE
""")


FETCH_APPROVER_FOR_UPDATE_QUERY = text("""
    SELECT *
    FROM remediation_approvers
    WHERE reviewer_reference = :reviewer_reference
    FOR UPDATE
""")


UPDATE_PROPOSAL_STATUS_QUERY = text("""
    UPDATE remediation_proposals
    SET
        proposal_status = :new_status,
        updated_at = CURRENT_TIMESTAMP
    WHERE proposal_id = :proposal_id
      AND proposal_status = :expected_status
    RETURNING *
""")


INSERT_PROPOSAL_AUDIT_QUERY = text("""
    INSERT INTO remediation_proposal_audit (
        proposal_id,
        event_type,
        previous_status,
        new_status,
        actor_reference,
        reviewer_reference,
        event_notes,
        event_details
    )
    VALUES (
        :proposal_id,
        :event_type,
        :previous_status,
        :new_status,
        :actor_reference,
        :reviewer_reference,
        :event_notes,
        CAST(:event_details AS JSONB)
    )
    RETURNING *
""")


# ============================================================
# VALIDATION
# ============================================================

APPROVAL_ROLES = {
    "SENIOR_DATA_STEWARD",
    "MDM_ADMIN",
}

VALID_DECISIONS = {
    "APPROVED",
    "REJECTED",
}

ACTIVE_PROPOSAL_STATUSES = {
    "DRAFT",
    "PENDING_APPROVAL",
    "APPROVED",
}


def _validate_positive_integer(value, label: str) -> int:
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or value <= 0
    ):
        raise ValueError(f"{label} must be a positive integer.")

    return value


def _validate_reference(value, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a nonempty string.")

    return value.strip()


def _validate_decision_notes(decision_notes: str) -> str:
    if (
        not isinstance(decision_notes, str)
        or not decision_notes.strip()
    ):
        raise ValueError(
            "Decision notes are required and cannot be empty."
        )

    return decision_notes.strip()


def _serialize_event_details(event_details: dict) -> str:
    try:
        return json.dumps(
            event_details,
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "Audit event details must contain valid JSON data."
        ) from exc


# ============================================================
# PROPOSAL SUBMISSION
# ============================================================

def submit_remediation_proposal(
    proposal_id: int,
    submitted_by: str,
    submission_notes: str | None = None,
    db_engine=None,
) -> dict:
    """
    Submit a DRAFT proposal for human approval.

    Changes:
        DRAFT -> PENDING_APPROVAL

    Creates:
        SUBMITTED_FOR_APPROVAL audit event

    This function does not modify patient_records.
    """

    proposal_id = _validate_positive_integer(
        proposal_id,
        "proposal_id",
    )

    submitted_by = _validate_reference(
        submitted_by,
        "submitted_by",
    )

    if (
        submission_notes is not None
        and not isinstance(submission_notes, str)
    ):
        raise ValueError(
            "submission_notes must be a string or None."
        )

    if submission_notes is not None:
        submission_notes = submission_notes.strip() or None

    active_engine = db_engine or engine

    with active_engine.begin() as connection:

        proposal_row = connection.execute(
            FETCH_PROPOSAL_FOR_UPDATE_QUERY,
            {"proposal_id": proposal_id},
        ).mappings().first()

        if proposal_row is None:
            raise LookupError(
                f"Remediation proposal {proposal_id} does not exist."
            )

        proposal = dict(proposal_row)
        previous_status = proposal["proposal_status"]

        if previous_status != "DRAFT":
            raise ValueError(
                "Only DRAFT proposals can be submitted for approval. "
                f"Current status: {previous_status}."
            )

        updated_row = connection.execute(
            UPDATE_PROPOSAL_STATUS_QUERY,
            {
                "proposal_id": proposal_id,
                "expected_status": "DRAFT",
                "new_status": "PENDING_APPROVAL",
            },
        ).mappings().first()

        if updated_row is None:
            raise RuntimeError(
                "Proposal status could not be updated. "
                "It may have been changed by another process."
            )

        updated_proposal = dict(updated_row)

        audit_row = connection.execute(
            INSERT_PROPOSAL_AUDIT_QUERY,
            {
                "proposal_id": proposal_id,
                "event_type": "SUBMITTED_FOR_APPROVAL",
                "previous_status": previous_status,
                "new_status": "PENDING_APPROVAL",
                "actor_reference": submitted_by,
                "reviewer_reference": None,
                "event_notes": submission_notes,
                "event_details": _serialize_event_details({
                    "proposal_version": proposal[
                        "proposal_version"
                    ],
                    "review_case_id": proposal["review_case_id"],
                }),
            },
        ).mappings().first()

        if audit_row is None:
            raise RuntimeError(
                "Proposal submission audit event could not be created."
            )

        return {
            "proposal": updated_proposal,
            "audit_event": dict(audit_row),
        }


# ============================================================
# APPROVAL / REJECTION
# ============================================================

def _record_remediation_decision(
    proposal_id: int,
    decision: str,
    reviewer_reference: str,
    decision_notes: str,
    db_engine=None,
) -> dict:
    """
    Record an approval or rejection decision atomically.

    Only active SENIOR_DATA_STEWARD and MDM_ADMIN reviewers
    can make decisions.

    Proposal creators cannot approve their own proposals.
    """

    proposal_id = _validate_positive_integer(
        proposal_id,
        "proposal_id",
    )

    reviewer_reference = _validate_reference(
        reviewer_reference,
        "reviewer_reference",
    )

    decision_notes = _validate_decision_notes(decision_notes)

    if decision not in VALID_DECISIONS:
        raise ValueError(
            "Decision must be APPROVED or REJECTED."
        )

    active_engine = db_engine or engine

    with active_engine.begin() as connection:

        # Lock the proposal to prevent concurrent decisions.
        proposal_row = connection.execute(
            FETCH_PROPOSAL_FOR_UPDATE_QUERY,
            {"proposal_id": proposal_id},
        ).mappings().first()

        if proposal_row is None:
            raise LookupError(
                f"Remediation proposal {proposal_id} does not exist."
            )

        proposal = dict(proposal_row)
        previous_status = proposal["proposal_status"]

        if previous_status != "PENDING_APPROVAL":
            raise ValueError(
                "Only PENDING_APPROVAL proposals can be decided. "
                f"Current status: {previous_status}."
            )

        # Lock and verify the reviewer registration.
        reviewer_row = connection.execute(
            FETCH_APPROVER_FOR_UPDATE_QUERY,
            {
                "reviewer_reference": reviewer_reference,
            },
        ).mappings().first()

        if reviewer_row is None:
            raise PermissionError(
                "Reviewer is not registered as an authorized approver."
            )

        reviewer = dict(reviewer_row)

        if not reviewer["is_active"]:
            raise PermissionError(
                "Reviewer is inactive and cannot make decisions."
            )

        reviewer_role = reviewer["reviewer_role"]

        if reviewer_role not in APPROVAL_ROLES:
            raise PermissionError(
                f"Reviewer role {reviewer_role} is not authorized "
                "to approve or reject remediation proposals."
            )

        # Enforce maker-checker separation.
        if reviewer_reference == proposal["created_by"]:
            raise PermissionError(
                "A proposal creator cannot approve or reject "
                "their own proposal."
            )

        # Update the proposal status.
        updated_row = connection.execute(
            UPDATE_PROPOSAL_STATUS_QUERY,
            {
                "proposal_id": proposal_id,
                "expected_status": "PENDING_APPROVAL",
                "new_status": decision,
            },
        ).mappings().first()

        if updated_row is None:
            raise RuntimeError(
                "Proposal decision could not be recorded. "
                "It may have been changed by another process."
            )

        updated_proposal = dict(updated_row)

        # Insert the corresponding audit event.
        audit_row = connection.execute(
            INSERT_PROPOSAL_AUDIT_QUERY,
            {
                "proposal_id": proposal_id,
                "event_type": decision,
                "previous_status": previous_status,
                "new_status": decision,
                "actor_reference": reviewer_reference,
                "reviewer_reference": reviewer_reference,
                "event_notes": decision_notes,
                "event_details": _serialize_event_details({
                    "reviewer_role": reviewer_role,
                    "decision": decision,
                }),
            },
        ).mappings().first()

        if audit_row is None:
            raise RuntimeError(
                "Proposal decision audit event could not be created."
            )

        return {
            "proposal": updated_proposal,
            "audit_event": dict(audit_row),
        }


def approve_remediation_proposal(
    proposal_id: int,
    reviewer_reference: str,
    decision_notes: str,
    db_engine=None,
) -> dict:
    """Approve a proposal awaiting human approval."""

    return _record_remediation_decision(
        proposal_id=proposal_id,
        decision="APPROVED",
        reviewer_reference=reviewer_reference,
        decision_notes=decision_notes,
        db_engine=db_engine,
    )


def reject_remediation_proposal(
    proposal_id: int,
    reviewer_reference: str,
    decision_notes: str,
    db_engine=None,
) -> dict:
    """Reject a proposal awaiting human approval."""

    return _record_remediation_decision(
        proposal_id=proposal_id,
        decision="REJECTED",
        reviewer_reference=reviewer_reference,
        decision_notes=decision_notes,
        db_engine=db_engine,
    )





def supersede_remediation_proposal(
    proposal_id: int,
    reviewer_reference: str,
    supersede_notes: str,
    db_engine=None,
):
    """
    Supersede an active remediation proposal.

    Only an active SENIOR_DATA_STEWARD or MDM_ADMIN can
    supersede a proposal.

    The proposal status update and audit event are committed
    atomically.
    """

    proposal_id = _validate_positive_integer(
        proposal_id,
        "proposal_id",
    )

    reviewer_reference = _validate_reference(
        reviewer_reference,
        "reviewer_reference",
    )

    supersede_notes = _validate_decision_notes(
        supersede_notes,
    )

    if db_engine is None:
        db_engine = engine

    with db_engine.begin() as connection:

        # Lock the proposal to prevent concurrent lifecycle changes.
        proposal = (
            connection.execute(
                FETCH_PROPOSAL_FOR_UPDATE_QUERY,
                {"proposal_id": proposal_id},
            )
            .mappings()
            .first()
        )

        if proposal is None:
            raise ValueError(
                f"Remediation proposal {proposal_id} does not exist."
            )

        previous_status = proposal["proposal_status"]

        if previous_status not in ACTIVE_PROPOSAL_STATUSES:
            raise ValueError(
                f"Proposal {proposal_id} cannot be superseded "
                f"because its current status is {previous_status}."
            )

        # Lock and validate the reviewer account.
        approver = (
            connection.execute(
                FETCH_APPROVER_FOR_UPDATE_QUERY,
                {"reviewer_reference": reviewer_reference},
            )
            .mappings()
            .first()
        )

        if approver is None:
            raise ValueError(
                f"Reviewer {reviewer_reference} is not registered."
            )

        if not approver["is_active"]:
            raise ValueError(
                f"Reviewer {reviewer_reference} is inactive."
            )

        reviewer_role = approver["reviewer_role"]

        if reviewer_role not in APPROVAL_ROLES:
            raise ValueError(
                "Only SENIOR_DATA_STEWARD or MDM_ADMIN "
                "can supersede remediation proposals."
            )

        # Enforce maker-checker separation.
        if proposal["created_by"] == reviewer_reference:
            raise ValueError(
                "The proposal creator cannot supersede their own proposal."
            )

        # Update only if the status has not changed.
        updated_proposal = (
            connection.execute(
                UPDATE_PROPOSAL_STATUS_QUERY,
                {
                    "proposal_id": proposal_id,
                    "new_status": "SUPERSEDED",
                    "expected_status": previous_status,
                },
            )
            .mappings()
            .first()
        )

        if updated_proposal is None:
            raise RuntimeError(
                "Proposal status update failed. "
                "Its status may have changed concurrently."
            )

        # Record the lifecycle event in the same transaction.
        event_details = {
            "reviewer_role": reviewer_role,
            "superseded_from_status": previous_status,
        }

        connection.execute(
            INSERT_PROPOSAL_AUDIT_QUERY,
            {
                "proposal_id": proposal_id,
                "event_type": "SUPERSEDED",
                "previous_status": previous_status,
                "new_status": "SUPERSEDED",
                "actor_reference": reviewer_reference,
                "reviewer_reference": reviewer_reference,
                "event_notes": supersede_notes,
                "event_details": _serialize_event_details(
                    event_details
                ),
            },
        )

        return {
            "updated": True,
            "proposal": dict(updated_proposal),
        }