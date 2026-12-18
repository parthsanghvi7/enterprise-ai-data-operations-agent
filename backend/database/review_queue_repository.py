import json

from sqlalchemy import text

from backend.database.connection import engine


VALID_CLASSIFICATIONS = {
    "WEAK",
    "POSSIBLE",
    "STRONG",
}

VALID_REVIEW_STATUSES = {
    "PENDING_REVIEW",
    "CONFIRMED_DUPLICATE",
    "REJECTED",
    "NEEDS_MORE_INFORMATION",
}

VALID_REVIEW_DECISIONS = {
    "CONFIRMED_DUPLICATE",
    "REJECTED",
    "NEEDS_MORE_INFORMATION",
}


INSERT_REVIEW_CASE_QUERY = text("""
    INSERT INTO duplicate_review_cases (
        patient_a_source_system_id,
        patient_a_source_patient_id,
        patient_b_source_system_id,
        patient_b_source_patient_id,
        match_score,
        classification,
        evidence_coverage,
        blocking_rules,
        investigation_report,
        review_status
    )
    VALUES (
        :patient_a_source_system_id,
        :patient_a_source_patient_id,
        :patient_b_source_system_id,
        :patient_b_source_patient_id,
        :match_score,
        :classification,
        :evidence_coverage,
        CAST(:blocking_rules AS JSONB),
        CAST(:investigation_report AS JSONB),
        'PENDING_REVIEW'
    )
    ON CONFLICT (
        patient_a_source_system_id,
        patient_a_source_patient_id,
        patient_b_source_system_id,
        patient_b_source_patient_id
    )
    DO NOTHING
    RETURNING *
""")


FETCH_REVIEW_CASE_BY_PAIR_QUERY = text("""
    SELECT *
    FROM duplicate_review_cases
    WHERE patient_a_source_system_id = :patient_a_source_system_id
      AND patient_a_source_patient_id = :patient_a_source_patient_id
      AND patient_b_source_system_id = :patient_b_source_system_id
      AND patient_b_source_patient_id = :patient_b_source_patient_id
""")


FETCH_REVIEW_CASE_BY_ID_QUERY = text("""
    SELECT *
    FROM duplicate_review_cases
    WHERE review_case_id = :review_case_id
""")


FETCH_PENDING_REVIEW_CASES_QUERY = text("""
    SELECT *
    FROM duplicate_review_cases
    WHERE review_status = 'PENDING_REVIEW'
    ORDER BY created_at ASC, review_case_id ASC
    LIMIT :limit
""")


UPDATE_REVIEW_DECISION_QUERY = text("""
    UPDATE duplicate_review_cases
    SET
        review_status = :new_status,
        reviewer_reference = :reviewer_reference,
        reviewed_at = CURRENT_TIMESTAMP,
        decision_notes = :decision_notes,
        updated_at = CURRENT_TIMESTAMP
    WHERE review_case_id = :review_case_id
      AND review_status IN (
          'PENDING_REVIEW',
          'NEEDS_MORE_INFORMATION'
      )
    RETURNING *
""")


INSERT_REVIEW_AUDIT_QUERY = text("""
    INSERT INTO duplicate_review_audit (
        review_case_id,
        event_type,
        previous_status,
        new_status,
        actor_reference,
        event_notes,
        event_details
    )
    VALUES (
        :review_case_id,
        :event_type,
        :previous_status,
        :new_status,
        :actor_reference,
        :event_notes,
        CAST(:event_details AS JSONB)
    )
    RETURNING *
""")


def _validate_identity(patient: dict, label: str) -> tuple[int, str]:
    """Validate and return a source-qualified patient identity."""

    if not isinstance(patient, dict):
        raise ValueError(f"{label} must be a dictionary.")

    source_system_id = patient.get("source_system_id")
    source_patient_id = patient.get("source_patient_id")

    if (
        isinstance(source_system_id, bool)
        or not isinstance(source_system_id, int)
        or source_system_id <= 0
    ):
        raise ValueError(
            f"{label} must have a positive integer source_system_id."
        )

    if (
        not isinstance(source_patient_id, str)
        or not source_patient_id.strip()
    ):
        raise ValueError(
            f"{label} must have a nonempty source_patient_id."
        )

    return source_system_id, source_patient_id.strip()


def _get_canonical_pair(
    patient_a: dict,
    patient_b: dict,
) -> tuple[tuple[int, str], tuple[int, str]]:
    """Return the two identities in a consistent order."""

    identity_a = _validate_identity(patient_a, "patient_a")
    identity_b = _validate_identity(patient_b, "patient_b")

    if identity_a == identity_b:
        raise ValueError(
            "A review case cannot contain the same patient twice."
        )

    return tuple(sorted((identity_a, identity_b)))


def _validate_report(report: dict) -> dict:
    """Validate the investigation report before persistence."""

    if not isinstance(report, dict):
        raise ValueError("Investigation report must be a dictionary.")

    if report.get("review_status") != "PENDING_REVIEW":
        raise ValueError(
            "Only reports with PENDING_REVIEW status can be queued."
        )

    if report.get("requires_human_approval") is not True:
        raise ValueError(
            "The investigation report must require human approval."
        )

    patient_a = report.get("patient_a")
    patient_b = report.get("patient_b")

    identity_a = _validate_identity(patient_a, "patient_a")
    identity_b = _validate_identity(patient_b, "patient_b")

    if identity_a == identity_b:
        raise ValueError(
            "A review case cannot contain the same patient twice."
        )

    match_score = report.get("match_score")
    evidence_coverage = report.get("evidence_coverage")
    classification = report.get("classification")

    if (
        isinstance(match_score, bool)
        or not isinstance(match_score, (int, float))
        or not 0 <= match_score <= 1
    ):
        raise ValueError("match_score must be between 0 and 1.")

    if (
        isinstance(evidence_coverage, bool)
        or not isinstance(evidence_coverage, (int, float))
        or not 0 <= evidence_coverage <= 1
    ):
        raise ValueError(
            "evidence_coverage must be between 0 and 1."
        )

    if classification not in VALID_CLASSIFICATIONS:
        raise ValueError("Invalid matching classification.")

    blocking_rules = report.get("blocking_rules", [])

    if not isinstance(blocking_rules, list):
        raise ValueError("blocking_rules must be a list.")

    if not all(isinstance(rule, str) for rule in blocking_rules):
        raise ValueError("Every blocking rule must be a string.")

    # Ensure the complete report can be serialized to JSON.
    try:
        json.dumps(report, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "Investigation report must contain valid JSON data."
        ) from exc

    return {
        "identity_a": identity_a,
        "identity_b": identity_b,
        "match_score": match_score,
        "classification": classification,
        "evidence_coverage": evidence_coverage,
        "blocking_rules": blocking_rules,
    }


def create_review_case(
    investigation_report: dict,
    reviewer_reference: str | None = None,
    db_engine=None,
) -> dict:
    """
    Create a review case and its initial audit event.

    If the same patient pair already exists, return the existing case
    without creating another case or audit event.
    """

    validated = _validate_report(investigation_report)

    identity_a, identity_b = _get_canonical_pair(
        investigation_report["patient_a"],
        investigation_report["patient_b"],
    )

    if reviewer_reference is not None:
        if (
            not isinstance(reviewer_reference, str)
            or not reviewer_reference.strip()
        ):
            raise ValueError(
                "reviewer_reference must be a nonempty string."
            )

        reviewer_reference = reviewer_reference.strip()

    active_engine = db_engine or engine

    parameters = {
        "patient_a_source_system_id": identity_a[0],
        "patient_a_source_patient_id": identity_a[1],
        "patient_b_source_system_id": identity_b[0],
        "patient_b_source_patient_id": identity_b[1],
        "match_score": validated["match_score"],
        "classification": validated["classification"],
        "evidence_coverage": validated["evidence_coverage"],
        "blocking_rules": json.dumps(
            validated["blocking_rules"]
        ),
        "investigation_report": json.dumps(
            investigation_report
        ),
    }

    with active_engine.begin() as connection:
        inserted = connection.execute(
            INSERT_REVIEW_CASE_QUERY,
            parameters,
        ).mappings().first()

        if inserted is None:
            existing = connection.execute(
                FETCH_REVIEW_CASE_BY_PAIR_QUERY,
                parameters,
            ).mappings().first()

            if existing is None:
                raise RuntimeError(
                    "Review case could not be created or retrieved."
                )

            return {
                "created": False,
                "review_case": dict(existing),
            }

        review_case = dict(inserted)

        audit = connection.execute(
            INSERT_REVIEW_AUDIT_QUERY,
            {
                "review_case_id": review_case["review_case_id"],
                "event_type": "CASE_CREATED",
                "previous_status": None,
                "new_status": "PENDING_REVIEW",
                "actor_reference": reviewer_reference,
                "event_notes": "Review case created.",
                "event_details": json.dumps({
                    "match_score": validated["match_score"],
                    "classification": validated["classification"],
                }),
            },
        ).mappings().first()

        if audit is None:
            raise RuntimeError(
                "Initial audit event could not be created."
            )

        return {
            "created": True,
            "review_case": review_case,
        }


def get_review_case(
    review_case_id: int,
    db_engine=None,
) -> dict:
    """Retrieve one review case using its database ID."""

    if (
        isinstance(review_case_id, bool)
        or not isinstance(review_case_id, int)
        or review_case_id <= 0
    ):
        raise ValueError("review_case_id must be a positive integer.")

    active_engine = db_engine or engine

    with active_engine.connect() as connection:
        result = connection.execute(
            FETCH_REVIEW_CASE_BY_ID_QUERY,
            {"review_case_id": review_case_id},
        ).mappings().first()

    if result is None:
        raise LookupError(
            f"Review case {review_case_id} does not exist."
        )

    return dict(result)


def get_pending_review_cases(
    limit: int = 50,
    db_engine=None,
) -> list[dict]:
    """Retrieve pending cases in creation order."""

    if (
        isinstance(limit, bool)
        or not isinstance(limit, int)
        or not 1 <= limit <= 500
    ):
        raise ValueError("limit must be an integer between 1 and 500.")

    active_engine = db_engine or engine

    with active_engine.connect() as connection:
        results = connection.execute(
            FETCH_PENDING_REVIEW_CASES_QUERY,
            {"limit": limit},
        ).mappings().all()

    return [dict(row) for row in results]


def record_review_decision(
    review_case_id: int,
    decision: str,
    reviewer_reference: str,
    decision_notes: str | None = None,
    db_engine=None,
) -> dict:
    """
    Record a human review decision and its audit event atomically.

    Only pending cases and cases needing more information can receive
    another decision. Terminal cases cannot be decided again.
    """

    if (
        isinstance(review_case_id, bool)
        or not isinstance(review_case_id, int)
        or review_case_id <= 0
    ):
        raise ValueError("review_case_id must be a positive integer.")

    if decision not in VALID_REVIEW_DECISIONS:
        raise ValueError(
            "Decision must be CONFIRMED_DUPLICATE, REJECTED, "
            "or NEEDS_MORE_INFORMATION."
        )

    if (
        not isinstance(reviewer_reference, str)
        or not reviewer_reference.strip()
    ):
        raise ValueError("A reviewer_reference is required.")

    reviewer_reference = reviewer_reference.strip()

    if decision_notes is not None and not isinstance(decision_notes, str):
        raise ValueError("decision_notes must be a string or None.")

    active_engine = db_engine or engine

    with active_engine.begin() as connection:
        existing = connection.execute(
            FETCH_REVIEW_CASE_BY_ID_QUERY,
            {"review_case_id": review_case_id},
        ).mappings().first()

        if existing is None:
            raise LookupError(
                f"Review case {review_case_id} does not exist."
            )

        previous_status = existing["review_status"]

        if previous_status not in {
            "PENDING_REVIEW",
            "NEEDS_MORE_INFORMATION",
        }:
            raise ValueError(
                f"Review case cannot be decided from status "
                f"{previous_status}."
            )

        updated = connection.execute(
            UPDATE_REVIEW_DECISION_QUERY,
            {
                "review_case_id": review_case_id,
                "new_status": decision,
                "reviewer_reference": reviewer_reference,
                "decision_notes": decision_notes,
            },
        ).mappings().first()

        if updated is None:
            raise RuntimeError(
                "Review case was not updated. "
                "It may have been changed by another reviewer."
            )

        audit = connection.execute(
            INSERT_REVIEW_AUDIT_QUERY,
            {
                "review_case_id": review_case_id,
                "event_type": "REVIEW_DECISION",
                "previous_status": previous_status,
                "new_status": decision,
                "actor_reference": reviewer_reference,
                "event_notes": decision_notes,
                "event_details": json.dumps({
                    "decision": decision,
                }),
            },
        ).mappings().first()

        if audit is None:
            raise RuntimeError(
                "Review audit event could not be created."
            )

        return {
            "review_case": dict(updated),
            "audit_event": dict(audit),
        }