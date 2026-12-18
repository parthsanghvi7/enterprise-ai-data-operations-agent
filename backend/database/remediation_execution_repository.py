import json
from datetime import date, datetime

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from backend.remediation.golden_record import (
    GOLDEN_RECORD_FIELDS,
    get_patient_identity,
)

from backend.database.patient_identity_repository import (
    acquire_identity_mapping_lock,
)


# ============================================================
# SQL QUERIES
# ============================================================

FETCH_PROPOSAL_FOR_UPDATE_QUERY = text("""
    SELECT *
    FROM remediation_proposals
    WHERE proposal_id = :proposal_id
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
    ORDER BY source_system_id, source_patient_id
    FOR UPDATE
""")


FETCH_EXISTING_IDENTITY_MAPPINGS_QUERY = text("""
    SELECT *
    FROM patient_identity_cross_references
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


UPDATE_SURVIVOR_PATIENT_QUERY = text("""
    UPDATE patient_records
    SET
        first_name = :first_name,
        middle_name = :middle_name,
        last_name = :last_name,
        date_of_birth = :date_of_birth,
        gender = :gender,
        phone = :phone,
        email = :email,
        address = :address,
        city = :city,
        state = :state,
        postal_code = :postal_code,
        updated_at = CURRENT_TIMESTAMP
    WHERE
        source_system_id = :survivor_source_system_id
        AND source_patient_id = :survivor_source_patient_id
    RETURNING *
""")


INSERT_IDENTITY_CROSS_REFERENCE_QUERY = text("""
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
        :relationship_type,
        :created_by
    )
    RETURNING *
""")


UPDATE_PROPOSAL_EXECUTED_QUERY = text("""
    UPDATE remediation_proposals
    SET
        proposal_status = 'EXECUTED',
        updated_at = CURRENT_TIMESTAMP
    WHERE
        proposal_id = :proposal_id
        AND proposal_status = 'APPROVED'
    RETURNING *
""")


INSERT_EXECUTION_AUDIT_QUERY = text("""
    INSERT INTO remediation_execution_audit (
        proposal_id,
        actor_reference,
        patient_a_before_snapshot,
        patient_b_before_snapshot,
        survivor_after_snapshot,
        applied_golden_record,
        cross_reference_records
    )
    VALUES (
        :proposal_id,
        :actor_reference,
        CAST(:patient_a_before_snapshot AS JSONB),
        CAST(:patient_b_before_snapshot AS JSONB),
        CAST(:survivor_after_snapshot AS JSONB),
        CAST(:applied_golden_record AS JSONB),
        CAST(:cross_reference_records AS JSONB)
    )
    RETURNING *
""")


FETCH_EXECUTION_AUDIT_QUERY = text("""
    SELECT *
    FROM remediation_execution_audit
    WHERE proposal_id = :proposal_id
""")


# ============================================================
# VALIDATION AND SERIALIZATION
# ============================================================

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


def _serialize_json(value) -> str:
    """Serialize dates and timestamps consistently for JSONB."""

    def json_default(item):
        if isinstance(item, (date, datetime)):
            return item.isoformat()

        raise TypeError(
            f"Object of type {type(item).__name__} "
            "is not JSON serializable."
        )

    return json.dumps(
        value,
        default=json_default,
        allow_nan=False,
    )


def _normalize_snapshot(snapshot: dict) -> dict:
    """
    Normalize database and JSONB snapshots to comparable dictionaries.

    Dates and timestamps are serialized as ISO strings.
    """

    return json.loads(_serialize_json(snapshot))


def _validate_proposal_snapshots(proposal: dict) -> None:
    """Validate the approved proposal's stored patient snapshots."""

    snapshot_a = proposal["patient_a_snapshot"]
    snapshot_b = proposal["patient_b_snapshot"]

    if not isinstance(snapshot_a, dict):
        raise ValueError("Patient A proposal snapshot must be an object.")

    if not isinstance(snapshot_b, dict):
        raise ValueError("Patient B proposal snapshot must be an object.")

    identity_a = get_patient_identity(snapshot_a)
    identity_b = get_patient_identity(snapshot_b)

    expected_a = {
        "source_system_id": proposal["patient_a_source_system_id"],
        "source_patient_id": proposal["patient_a_source_patient_id"],
    }

    expected_b = {
        "source_system_id": proposal["patient_b_source_system_id"],
        "source_patient_id": proposal["patient_b_source_patient_id"],
    }

    if identity_a != expected_a:
        raise ValueError(
            "Patient A snapshot identity does not match the proposal."
        )

    if identity_b != expected_b:
        raise ValueError(
            "Patient B snapshot identity does not match the proposal."
        )


def _validate_approved_golden_record(proposal: dict) -> dict:
    """Validate the exact golden record stored in the approved proposal."""

    golden_record = proposal["proposed_golden_record"]

    if not isinstance(golden_record, dict):
        raise ValueError("Approved golden record must be a JSON object.")

    if set(golden_record) != set(GOLDEN_RECORD_FIELDS):
        raise ValueError(
            "Approved golden record fields do not match "
            "the permitted golden-record fields."
        )

    survivor_identity = {
        "source_system_id": proposal["survivor_source_system_id"],
        "source_patient_id": proposal["survivor_source_patient_id"],
    }

    identity_a = {
        "source_system_id": proposal["patient_a_source_system_id"],
        "source_patient_id": proposal["patient_a_source_patient_id"],
    }

    identity_b = {
        "source_system_id": proposal["patient_b_source_system_id"],
        "source_patient_id": proposal["patient_b_source_patient_id"],
    }

    if survivor_identity not in (identity_a, identity_b):
        raise ValueError(
            "Approved survivor identity does not match either proposal patient."
        )

    return golden_record


def _prepare_golden_record_parameters(golden_record: dict) -> dict:
    """
    Prepare approved golden-record values for the patient UPDATE.

    PostgreSQL receives date_of_birth as a Python date object.
    """

    values = dict(golden_record)

    date_of_birth = values["date_of_birth"]

    if isinstance(date_of_birth, str):
        try:
            values["date_of_birth"] = date.fromisoformat(date_of_birth)
        except ValueError as exc:
            raise ValueError(
                "Approved date_of_birth must use ISO date format."
            ) from exc

    elif date_of_birth is not None and not isinstance(date_of_birth, date):
        raise ValueError(
            "Approved date_of_birth must be a date or None."
        )

    return values


# ============================================================
# DATABASE HELPERS
# ============================================================

def _fetch_locked_patient_records(
    connection,
    proposal: dict,
) -> tuple[dict, dict]:
    """Fetch and lock both patient records in deterministic order."""

    parameters = {
        "source_system_id_a": proposal["patient_a_source_system_id"],
        "source_patient_id_a": proposal["patient_a_source_patient_id"],
        "source_system_id_b": proposal["patient_b_source_system_id"],
        "source_patient_id_b": proposal["patient_b_source_patient_id"],
    }

    rows = connection.execute(
        FETCH_PATIENT_RECORDS_FOR_UPDATE_QUERY,
        parameters,
    ).mappings().all()

    records = {
        (
            row["source_system_id"],
            row["source_patient_id"],
        ): dict(row)
        for row in rows
    }

    if len(records) != len(rows):
        raise RuntimeError(
            "Duplicate source-qualified patient identities were returned."
        )

    identity_a = (
        proposal["patient_a_source_system_id"],
        proposal["patient_a_source_patient_id"],
    )

    identity_b = (
        proposal["patient_b_source_system_id"],
        proposal["patient_b_source_patient_id"],
    )

    if identity_a not in records or identity_b not in records:
        raise LookupError(
            "One or both patient records referenced by the proposal "
            "could not be found."
        )

    return records[identity_a], records[identity_b]


def _validate_patient_snapshots(
    proposal: dict,
    current_patient_a: dict,
    current_patient_b: dict,
) -> None:
    """Reject execution if either patient changed after proposal creation."""

    expected_a = _normalize_snapshot(proposal["patient_a_snapshot"])
    expected_b = _normalize_snapshot(proposal["patient_b_snapshot"])

    actual_a = _normalize_snapshot(current_patient_a)
    actual_b = _normalize_snapshot(current_patient_b)

    if actual_a != expected_a:
        raise ValueError(
            "Patient A has changed since the remediation proposal "
            "was created. A new proposal and approval are required."
        )

    if actual_b != expected_b:
        raise ValueError(
            "Patient B has changed since the remediation proposal "
            "was created. A new proposal and approval are required."
        )


def _validate_no_existing_identity_mappings(
    connection,
    proposal: dict,
) -> None:
    """
    Prevent conflicting mappings and identity chains.

    Neither patient may already have a cross-reference mapping.
    """

    rows = connection.execute(
        FETCH_EXISTING_IDENTITY_MAPPINGS_QUERY,
        {
            "source_system_id_a": proposal["patient_a_source_system_id"],
            "source_patient_id_a": proposal["patient_a_source_patient_id"],
            "source_system_id_b": proposal["patient_b_source_system_id"],
            "source_patient_id_b": proposal["patient_b_source_patient_id"],
        },
    ).mappings().all()

    if rows:
        raise ValueError(
            "One or both patient identities already have an identity "
            "cross-reference mapping. Controlled re-parenting or "
            "mapping resolution is required before execution."
        )


def _create_identity_cross_references(
    connection,
    proposal: dict,
    actor_reference: str,
) -> list[dict]:
    """Create the GOLDEN self-reference and ALIAS mapping."""

    golden_identity = {
        "source_system_id": proposal["survivor_source_system_id"],
        "source_patient_id": proposal["survivor_source_patient_id"],
    }

    patient_a_identity = {
        "source_system_id": proposal["patient_a_source_system_id"],
        "source_patient_id": proposal["patient_a_source_patient_id"],
    }

    patient_b_identity = {
        "source_system_id": proposal["patient_b_source_system_id"],
        "source_patient_id": proposal["patient_b_source_patient_id"],
    }

    if golden_identity == patient_a_identity:
        alias_identity = patient_b_identity
    elif golden_identity == patient_b_identity:
        alias_identity = patient_a_identity
    else:
        raise ValueError(
            "Survivor identity does not match either proposal patient."
        )

    mapping_definitions = [
        {
            **golden_identity,
            **{
                "golden_source_system_id": golden_identity["source_system_id"],
                "golden_source_patient_id": golden_identity["source_patient_id"],
            },
            "relationship_type": "GOLDEN",
        },
        {
            **alias_identity,
            "golden_source_system_id": golden_identity["source_system_id"],
            "golden_source_patient_id": golden_identity["source_patient_id"],
            "relationship_type": "ALIAS",
        },
    ]

    created_mappings = []

    for mapping in mapping_definitions:
        result = connection.execute(
            INSERT_IDENTITY_CROSS_REFERENCE_QUERY,
            {
                **mapping,
                "proposal_id": proposal["proposal_id"],
                "created_by": actor_reference,
            },
        ).mappings().first()

        if result is None:
            raise RuntimeError(
                "Identity cross-reference creation returned no record."
            )

        created_mappings.append(dict(result))

    return created_mappings


# ============================================================
# CONTROLLED REMEDIATION EXECUTION
# ============================================================

def execute_remediation_proposal(
    proposal_id: int,
    actor_reference: str,
    db_engine=None,
) -> dict:
    """
    Execute an approved remediation proposal atomically.

    Safety guarantees:
    - Only APPROVED proposals can execute.
    - Proposal and patient records are locked.
    - Both current patient snapshots must match approved snapshots.
    - Only the survivor is updated.
    - The approved golden record is applied without recalculation.
    - GOLDEN and ALIAS cross-references are created.
    - Proposal status and execution audit are committed atomically.
    - Any failure rolls back all database changes.
    """

    proposal_id = _validate_positive_integer(
        proposal_id,
        "proposal_id",
    )

    actor_reference = _validate_reference(
        actor_reference,
        "actor_reference",
    )

    if db_engine is None:
        from backend.database.connection import engine
        db_engine = engine

    try:
        with db_engine.begin() as connection:

            # Prevent canonical identity resolution or other mapping
            # operations from running concurrently with this execution.
            acquire_identity_mapping_lock(
                connection=connection,
                shared=False,
            )

            # 1. Lock the proposal.
            proposal_row = connection.execute(
                FETCH_PROPOSAL_FOR_UPDATE_QUERY,
                {"proposal_id": proposal_id},
            ).mappings().first()

            if proposal_row is None:
                raise LookupError(
                    f"Remediation proposal {proposal_id} does not exist."
                )

            proposal = dict(proposal_row)

            if proposal["proposal_status"] != "APPROVED":
                raise ValueError(
                    "Only APPROVED remediation proposals can be executed. "
                    f"Current status: {proposal['proposal_status']}."
                )

            # 2. Validate the stored approved information.
            _validate_proposal_snapshots(proposal)
            golden_record = _validate_approved_golden_record(proposal)

            # 3. Lock both patient records.
            patient_a, patient_b = _fetch_locked_patient_records(
                connection,
                proposal,
            )

            # 4. Detect any changes since approval.
            _validate_patient_snapshots(
                proposal,
                patient_a,
                patient_b,
            )

            # 5. Ensure neither identity has already been mapped.
            _validate_no_existing_identity_mappings(
                connection,
                proposal,
            )

            # 6. Determine which locked patient is the survivor.
            survivor_identity = (
                proposal["survivor_source_system_id"],
                proposal["survivor_source_patient_id"],
            )

            patient_a_identity = (
                patient_a["source_system_id"],
                patient_a["source_patient_id"],
            )

            patient_b_identity = (
                patient_b["source_system_id"],
                patient_b["source_patient_id"],
            )

            if survivor_identity == patient_a_identity:
                survivor_before = patient_a
            elif survivor_identity == patient_b_identity:
                survivor_before = patient_b
            else:
                raise ValueError(
                    "Survivor identity does not match either locked patient."
                )

            # 7. Update only the survivor using stored approved values.
            update_parameters = _prepare_golden_record_parameters(
                golden_record
            )

            update_parameters.update({
                "survivor_source_system_id": survivor_identity[0],
                "survivor_source_patient_id": survivor_identity[1],
            })

            survivor_after_row = connection.execute(
                UPDATE_SURVIVOR_PATIENT_QUERY,
                update_parameters,
            ).mappings().first()

            if survivor_after_row is None:
                raise RuntimeError(
                    "The survivor patient record could not be updated."
                )

            survivor_after = dict(survivor_after_row)

            # 8. Create the GOLDEN and ALIAS mappings.
            created_mappings = _create_identity_cross_references(
                connection,
                proposal,
                actor_reference,
            )

            # 9. Change proposal status to EXECUTED.
            updated_proposal = connection.execute(
                UPDATE_PROPOSAL_EXECUTED_QUERY,
                {"proposal_id": proposal_id},
            ).mappings().first()

            if updated_proposal is None:
                raise RuntimeError(
                    "Proposal status could not be changed to EXECUTED."
                )

            # 10. Insert the successful execution audit.
            audit_parameters = {
                "proposal_id": proposal_id,
                "actor_reference": actor_reference,
                "patient_a_before_snapshot": _serialize_json(patient_a),
                "patient_b_before_snapshot": _serialize_json(patient_b),
                "survivor_after_snapshot": _serialize_json(survivor_after),
                "applied_golden_record": _serialize_json(golden_record),
                "cross_reference_records": _serialize_json(
                    created_mappings
                ),
            }

            audit_row = connection.execute(
                INSERT_EXECUTION_AUDIT_QUERY,
                audit_parameters,
            ).mappings().first()

            if audit_row is None:
                raise RuntimeError(
                    "Execution audit record could not be created."
                )

            # 11. Verify the audit and status before committing.
            verification_row = connection.execute(
                FETCH_EXECUTION_AUDIT_QUERY,
                {"proposal_id": proposal_id},
            ).mappings().first()

            if verification_row is None:
                raise RuntimeError(
                    "Execution audit verification failed."
                )

            return {
                "success": True,
                "proposal_id": proposal_id,
                "proposal_status": updated_proposal["proposal_status"],
                "survivor_identity": survivor_identity,
                "survivor_before": survivor_before,
                "survivor_after": survivor_after,
                "cross_reference_records": created_mappings,
                "execution_audit_id": verification_row[
                    "execution_audit_id"
                ],
            }

    except IntegrityError as exc:
        # A concurrent or conflicting mapping must not result in
        # a partial remediation.
        raise ValueError(
            "Database integrity validation prevented remediation "
            "execution. No changes were committed."
        ) from exc