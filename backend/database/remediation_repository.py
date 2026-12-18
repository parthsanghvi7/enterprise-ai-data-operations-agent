import json

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from backend.remediation.golden_record import (
    build_golden_record_proposal,
    get_patient_identity,
    validate_patient_identity,
)


FETCH_REVIEW_CASE_FOR_UPDATE_QUERY = text("""
    SELECT *
    FROM duplicate_review_cases
    WHERE review_case_id = :review_case_id
    FOR UPDATE
""")


FETCH_PATIENT_RECORDS_FOR_UPDATE_QUERY = text("""
    SELECT
        record_id,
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
        postal_code,
        created_at,
        updated_at
    FROM patient_records
    WHERE
        (
            source_system_id = :source_system_id_a
            AND source_patient_id = :source_patient_id_a
        )
        OR
        (
            source_system_id = :source_system_id_b
            AND source_patient_id = :source_patient_id_b
        )
    FOR UPDATE
""")


FETCH_PROPOSAL_BY_CASE_VERSION_QUERY = text("""
    SELECT *
    FROM remediation_proposals
    WHERE review_case_id = :review_case_id
      AND proposal_version = :proposal_version
""")


FETCH_PROPOSAL_BY_ID_QUERY = text("""
    SELECT *
    FROM remediation_proposals
    WHERE proposal_id = :proposal_id
""")


INSERT_REMEDIATION_PROPOSAL_QUERY = text("""
    INSERT INTO remediation_proposals (
        review_case_id,
        proposal_version,
        patient_a_source_system_id,
        patient_a_source_patient_id,
        patient_b_source_system_id,
        patient_b_source_patient_id,
        survivor_source_system_id,
        survivor_source_patient_id,
        patient_a_snapshot,
        patient_b_snapshot,
        proposed_golden_record,
        field_provenance,
        proposal_status,
        created_by
    )
    VALUES (
        :review_case_id,
        :proposal_version,
        :patient_a_source_system_id,
        :patient_a_source_patient_id,
        :patient_b_source_system_id,
        :patient_b_source_patient_id,
        :survivor_source_system_id,
        :survivor_source_patient_id,
        CAST(:patient_a_snapshot AS JSONB),
        CAST(:patient_b_snapshot AS JSONB),
        CAST(:proposed_golden_record AS JSONB),
        CAST(:field_provenance AS JSONB),
        'DRAFT',
        :created_by
    )
    RETURNING *
""")

FETCH_ACTIVE_PROPOSAL_BY_PATIENT_PAIR_QUERY = text("""
    SELECT
        proposal_id,
        proposal_status
    FROM remediation_proposals
    WHERE patient_a_source_system_id = :patient_a_source_system_id
      AND patient_a_source_patient_id = :patient_a_source_patient_id
      AND patient_b_source_system_id = :patient_b_source_system_id
      AND patient_b_source_patient_id = :patient_b_source_patient_id
      AND proposal_status IN (
          'DRAFT',
          'PENDING_APPROVAL',
          'APPROVED'
      )
    LIMIT 1
""")


def _validate_positive_integer(value, label: str) -> int:
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or value <= 0
    ):
        raise ValueError(f"{label} must be a positive integer.")

    return value


def _validate_created_by(created_by: str) -> str:
    if not isinstance(created_by, str) or not created_by.strip():
        raise ValueError("created_by must be a nonempty string.")

    return created_by.strip()


def _validate_survivor_identity(survivor_identity: dict) -> tuple[int, str]:
    validate_patient_identity(survivor_identity, "survivor_identity")

    return (
        survivor_identity["source_system_id"],
        survivor_identity["source_patient_id"].strip(),
    )


def _serialize_json(value) -> str:
    """Serialize database values such as dates and timestamps to JSON."""

    def json_default(item):
        if hasattr(item, "isoformat"):
            return item.isoformat()

        raise TypeError(
            f"Object of type {type(item).__name__} is not JSON serializable."
        )

    return json.dumps(
        value,
        default=json_default,
        allow_nan=False,
    )


def _fetch_patient_records(
    connection,
    review_case: dict,
) -> tuple[dict, dict]:
    """Fetch and validate the two records referenced by a review case."""

    identity_a = (
        review_case["patient_a_source_system_id"],
        review_case["patient_a_source_patient_id"],
    )
    identity_b = (
        review_case["patient_b_source_system_id"],
        review_case["patient_b_source_patient_id"],
    )

    if identity_a == identity_b:
        raise ValueError("Review case contains identical patient identities.")

    parameters = {
        "source_system_id_a": identity_a[0],
        "source_patient_id_a": identity_a[1],
        "source_system_id_b": identity_b[0],
        "source_patient_id_b": identity_b[1],
    }

    rows = connection.execute(
        FETCH_PATIENT_RECORDS_FOR_UPDATE_QUERY,
        parameters,
    ).mappings().all()

    records_by_identity = {
        (
            row["source_system_id"],
            row["source_patient_id"],
        ): dict(row)
        for row in rows
    }

    if len(records_by_identity) != len(rows):
        raise RuntimeError(
            "Database returned duplicate source-qualified patient identities."
        )

    missing_identities = [
        identity
        for identity in (identity_a, identity_b)
        if identity not in records_by_identity
    ]

    if missing_identities:
        raise LookupError(
            "Could not retrieve both patient records for the review case. "
            f"Missing identities: {missing_identities}"
        )

    return (
        records_by_identity[identity_a],
        records_by_identity[identity_b],
    )



def create_remediation_proposal(
    review_case_id: int,
    survivor_identity: dict,
    created_by: str,
    proposal_version: int = 1,
    db_engine=None,
) -> dict:
    """
    Create a draft golden-record proposal for a confirmed duplicate case.

    This function does not modify patient_records.

    Repeating the same request for the same case and version is idempotent.
    A different survivor cannot silently replace an existing proposal.

    Only one active proposal is permitted for a canonical patient pair.
    """

    review_case_id = _validate_positive_integer(
        review_case_id,
        "review_case_id",
    )
    proposal_version = _validate_positive_integer(
        proposal_version,
        "proposal_version",
    )
    survivor_tuple = _validate_survivor_identity(survivor_identity)
    created_by = _validate_created_by(created_by)

    if db_engine is None:
        from backend.database.connection import engine
        db_engine = engine

    try:
        with db_engine.begin() as connection:
            review_case_row = connection.execute(
                FETCH_REVIEW_CASE_FOR_UPDATE_QUERY,
                {"review_case_id": review_case_id},
            ).mappings().first()

            if review_case_row is None:
                raise LookupError(
                    f"Review case {review_case_id} does not exist."
                )

            review_case = dict(review_case_row)

            if review_case["review_status"] != "CONFIRMED_DUPLICATE":
                raise ValueError(
                    "A remediation proposal can only be created for a "
                    "CONFIRMED_DUPLICATE review case."
                )

            identity_a = (
                review_case["patient_a_source_system_id"],
                review_case["patient_a_source_patient_id"],
            )
            identity_b = (
                review_case["patient_b_source_system_id"],
                review_case["patient_b_source_patient_id"],
            )

            if survivor_tuple not in {identity_a, identity_b}:
                raise ValueError(
                    "The selected survivor must match one of the two "
                    "patients in the confirmed review case."
                )

            # 1. Preserve idempotency for the same case and version.
            existing_row = connection.execute(
                FETCH_PROPOSAL_BY_CASE_VERSION_QUERY,
                {
                    "review_case_id": review_case_id,
                    "proposal_version": proposal_version,
                },
            ).mappings().first()

            if existing_row is not None:
                existing = dict(existing_row)

                existing_survivor = (
                    existing["survivor_source_system_id"],
                    existing["survivor_source_patient_id"],
                )

                if existing_survivor != survivor_tuple:
                    raise ValueError(
                        "A proposal already exists for this case and "
                        "version with a different survivor. Use a new "
                        "proposal version."
                    )

                return {
                    "created": False,
                    "proposal": existing,
                }

            # 2. Check for an active proposal for this patient pair,
            # regardless of its review case or proposal version.
            active_proposal_row = connection.execute(
                FETCH_ACTIVE_PROPOSAL_BY_PATIENT_PAIR_QUERY,
                {
                    "patient_a_source_system_id": identity_a[0],
                    "patient_a_source_patient_id": identity_a[1],
                    "patient_b_source_system_id": identity_b[0],
                    "patient_b_source_patient_id": identity_b[1],
                },
            ).mappings().first()

            if active_proposal_row is not None:
                active_proposal = dict(active_proposal_row)

                raise ValueError(
                    f"An active remediation proposal already exists "
                    f"for this patient pair. "
                    f"Proposal ID: {active_proposal['proposal_id']}, "
                    f"status: {active_proposal['proposal_status']}. "
                    f"Supersede the existing proposal before creating "
                    f"a new one."
                )

            # 3. Fetch and lock both patient records.
            patient_a, patient_b = _fetch_patient_records(
                connection,
                review_case,
            )

            # Ensure the database records still match the review-case identities.
            if get_patient_identity(patient_a) != {
                "source_system_id": identity_a[0],
                "source_patient_id": identity_a[1],
            }:
                raise RuntimeError("Patient A identity validation failed.")

            if get_patient_identity(patient_b) != {
                "source_system_id": identity_b[0],
                "source_patient_id": identity_b[1],
            }:
                raise RuntimeError("Patient B identity validation failed.")

            # 4. Build the proposed golden record.
            golden_result = build_golden_record_proposal(
                patient_a=patient_a,
                patient_b=patient_b,
                survivor_identity={
                    "source_system_id": survivor_tuple[0],
                    "source_patient_id": survivor_tuple[1],
                },
            )

            # Keep field-level provenance together with conflict metadata.
            provenance_document = {
                "fields": golden_result["field_provenance"],
                "conflict_fields": golden_result["conflict_fields"],
                "requires_human_review": golden_result[
                    "requires_human_review"
                ],
            }

            parameters = {
                "review_case_id": review_case_id,
                "proposal_version": proposal_version,
                "patient_a_source_system_id": identity_a[0],
                "patient_a_source_patient_id": identity_a[1],
                "patient_b_source_system_id": identity_b[0],
                "patient_b_source_patient_id": identity_b[1],
                "survivor_source_system_id": survivor_tuple[0],
                "survivor_source_patient_id": survivor_tuple[1],
                "patient_a_snapshot": _serialize_json(patient_a),
                "patient_b_snapshot": _serialize_json(patient_b),
                "proposed_golden_record": _serialize_json(
                    golden_result["golden_record"]
                ),
                "field_provenance": _serialize_json(provenance_document),
                "created_by": created_by,
            }

            # 5. Insert the proposal.
            inserted_row = connection.execute(
                INSERT_REMEDIATION_PROPOSAL_QUERY,
                parameters,
            ).mappings().first()

            if inserted_row is None:
                raise RuntimeError(
                    "Remediation proposal could not be created."
                )

            return {
                "created": True,
                "proposal": dict(inserted_row),
            }

    except IntegrityError as exc:
        # The partial unique index is the final protection against
        # concurrent attempts to create an active proposal.
        original_error = getattr(exc, "orig", None)
        diagnostics = getattr(original_error, "diag", None)
        constraint_name = getattr(
            diagnostics,
            "constraint_name",
            None,
        )

        if constraint_name == "uq_remediation_active_patient_pair":
            raise ValueError(
                "Another active remediation proposal was created "
                "for this patient pair concurrently. "
                "Retrieve the existing proposal before retrying."
            ) from exc

        # Do not hide unrelated database integrity violations.
        raise



def get_remediation_proposal(
    proposal_id: int,
    db_engine=None,
) -> dict:
    """Retrieve a remediation proposal by its database ID."""

    proposal_id = _validate_positive_integer(
        proposal_id,
        "proposal_id",
    )

    if db_engine is None:
        from backend.database.connection import engine
        db_engine = engine

    with db_engine.connect() as connection:
        result = connection.execute(
            FETCH_PROPOSAL_BY_ID_QUERY,
            {"proposal_id": proposal_id},
        ).mappings().first()

    if result is None:
        raise LookupError(
            f"Remediation proposal {proposal_id} does not exist."
        )

    return dict(result)