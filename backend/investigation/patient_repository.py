from sqlalchemy import text


FETCH_CANDIDATE_PATIENTS_QUERY = text("""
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
""")


def fetch_candidate_patient_records(
    candidate: dict,
    db_engine=None,
) -> tuple[dict, dict]:
    """
    Retrieve both patient records associated with a match candidate.

    Uses source-qualified identities to avoid retrieving the wrong record.
    This function performs read-only database access.
    """

    if not isinstance(candidate, dict):
        raise TypeError("candidate must be a dictionary.")

    patient_a = candidate.get("patient_a")
    patient_b = candidate.get("patient_b")

    if not isinstance(patient_a, dict) or not isinstance(patient_b, dict):
        raise ValueError(
            "Candidate must contain patient_a and patient_b identities."
        )

    identity_values = [
        patient_a.get("source_system_id"),
        patient_a.get("source_patient_id"),
        patient_b.get("source_system_id"),
        patient_b.get("source_patient_id"),
    ]

    if any(value is None or value == "" for value in identity_values):
        raise ValueError("Candidate contains an incomplete patient identity.")

    identity_a = (
        patient_a["source_system_id"],
        patient_a["source_patient_id"],
    )

    identity_b = (
        patient_b["source_system_id"],
        patient_b["source_patient_id"],
    )

    if identity_a == identity_b:
        raise ValueError("Candidate must contain two different patient records.")

    # Import the existing engine only when one was not supplied.
    if db_engine is None:
        from backend.database.connection import engine
        db_engine = engine

    parameters = {
        "source_system_id_a": identity_a[0],
        "source_patient_id_a": identity_a[1],
        "source_system_id_b": identity_b[0],
        "source_patient_id_b": identity_b[1],
    }

    with db_engine.connect() as connection:
        result = connection.execute(
            FETCH_CANDIDATE_PATIENTS_QUERY,
            parameters,
        )

        rows = result.mappings().all()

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
            "Could not retrieve all patient records for the candidate. "
            f"Missing identities: {missing_identities}"
        )

    return (
        records_by_identity[identity_a],
        records_by_identity[identity_b],
    )