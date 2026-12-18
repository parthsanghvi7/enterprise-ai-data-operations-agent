from contextlib import contextmanager

from sqlalchemy import text


# Shared lock identifiers used by every operation that reads
# or changes canonical identity mappings.
IDENTITY_MAPPING_LOCK_NAMESPACE = 731942
IDENTITY_MAPPING_LOCK_ID = 1

ACQUIRE_SHARED_IDENTITY_MAPPING_LOCK_QUERY = text("""
    SELECT pg_advisory_xact_lock_shared(
        :lock_namespace,
        :lock_id
    )
""")

ACQUIRE_EXCLUSIVE_IDENTITY_MAPPING_LOCK_QUERY = text("""
    SELECT pg_advisory_xact_lock(
        :lock_namespace,
        :lock_id
    )
""")



FETCH_IDENTITY_MAPPING_QUERY = text("""
    SELECT
        cross_reference_id,
        source_system_id,
        source_patient_id,
        golden_source_system_id,
        golden_source_patient_id,
        proposal_id,
        relationship_type
    FROM patient_identity_cross_references
    WHERE
        source_system_id = :source_system_id
        AND source_patient_id = :source_patient_id
""")


def _validate_patient_identity(identity: dict) -> dict:
    """Validate and normalize a source-qualified patient identity."""

    if not isinstance(identity, dict):
        raise TypeError("identity must be a dictionary.")

    source_system_id = identity.get("source_system_id")
    source_patient_id = identity.get("source_patient_id")

    if (
        isinstance(source_system_id, bool)
        or not isinstance(source_system_id, int)
        or source_system_id <= 0
    ):
        raise ValueError("source_system_id must be a positive integer.")

    if (
        not isinstance(source_patient_id, str)
        or not source_patient_id.strip()
    ):
        raise ValueError("source_patient_id must be a nonempty string.")

    return {
        "source_system_id": source_system_id,
        "source_patient_id": source_patient_id.strip(),
    }


def _get_mapping_for_identity(connection, identity: dict):
    """Retrieve the cross-reference row for one source identity."""

    return connection.execute(
        FETCH_IDENTITY_MAPPING_QUERY,
        identity,
    ).mappings().first()


def resolve_canonical_patient_identity(
    identity: dict,
    db_engine=None,
) -> dict:
    """
    Resolve a source-qualified patient identity to its canonical identity.

    Resolution rules:
    - No mapping: the source identity is its own canonical identity.
    - GOLDEN mapping: the identity must point to itself.
    - ALIAS mapping: its target must have a valid GOLDEN self-mapping.

    This function is read-only. It does not modify patient records
    or identity cross-reference mappings.
    """

    source_identity = _validate_patient_identity(identity)

    if db_engine is None:
        from backend.database.connection import engine

        db_engine = engine

    with db_engine.connect() as connection:
        mapping_row = _get_mapping_for_identity(
            connection,
            source_identity,
        )

        # An identity without a cross-reference is its own canonical identity.
        if mapping_row is None:
            return {
                "source_identity": source_identity,
                "canonical_identity": source_identity.copy(),
                "resolution_status": "UNMAPPED",
                "relationship_type": None,
                "cross_reference_id": None,
                "proposal_id": None,
            }

        mapping = dict(mapping_row)

        relationship_type = mapping["relationship_type"]

        golden_identity = {
            "source_system_id": mapping["golden_source_system_id"],
            "source_patient_id": mapping["golden_source_patient_id"],
        }

        mapped_source_identity = {
            "source_system_id": mapping["source_system_id"],
            "source_patient_id": mapping["source_patient_id"],
        }

        if mapped_source_identity != source_identity:
            raise RuntimeError(
                "Identity mapping returned a different source identity."
            )

        if relationship_type == "GOLDEN":
            if source_identity != golden_identity:
                raise RuntimeError(
                    "Invalid GOLDEN mapping: the identity does not "
                    "map to itself."
                )

            return {
                "source_identity": source_identity,
                "canonical_identity": golden_identity,
                "resolution_status": "GOLDEN",
                "relationship_type": "GOLDEN",
                "cross_reference_id": mapping["cross_reference_id"],
                "proposal_id": mapping["proposal_id"],
            }

        if relationship_type != "ALIAS":
            raise RuntimeError(
                f"Unsupported identity relationship type: "
                f"{relationship_type!r}."
            )

        if source_identity == golden_identity:
            raise RuntimeError(
                "Invalid ALIAS mapping: an alias cannot map to itself."
            )

        # An alias must point directly to a GOLDEN self-mapping.
        # We deliberately do not follow alias-to-alias chains.
        golden_mapping_row = _get_mapping_for_identity(
            connection,
            golden_identity,
        )

        if golden_mapping_row is None:
            raise RuntimeError(
                "Invalid ALIAS mapping: its canonical target has no "
                "identity cross-reference."
            )

        golden_mapping = dict(golden_mapping_row)

        if golden_mapping["relationship_type"] != "GOLDEN":
            raise RuntimeError(
                "Invalid ALIAS mapping: its canonical target is not "
                "a GOLDEN identity. Alias chains are not supported."
            )

        actual_golden_identity = {
            "source_system_id": golden_mapping["source_system_id"],
            "source_patient_id": golden_mapping["source_patient_id"],
        }

        golden_mapping_target = {
            "source_system_id": golden_mapping["golden_source_system_id"],
            "source_patient_id": golden_mapping["golden_source_patient_id"],
        }

        if actual_golden_identity != golden_identity:
            raise RuntimeError(
                "Invalid ALIAS mapping: the target mapping belongs "
                "to a different source identity."
            )

        if golden_mapping_target != golden_identity:
            raise RuntimeError(
                "Invalid GOLDEN mapping: the canonical identity "
                "does not point to itself."
            )

        return {
            "source_identity": source_identity,
            "canonical_identity": golden_identity,
            "resolution_status": "ALIAS",
            "relationship_type": "ALIAS",
            "cross_reference_id": mapping["cross_reference_id"],
            "proposal_id": mapping["proposal_id"],
            "golden_cross_reference_id": golden_mapping[
                "cross_reference_id"
            ],
            "golden_proposal_id": golden_mapping["proposal_id"],
        }


def acquire_identity_mapping_lock(
    connection,
    shared: bool,
) -> None:
    """
    Acquire a transaction-level advisory lock for identity mappings.

    Shared locks allow concurrent canonicalization workflows.
    Exclusive locks prevent concurrent mapping reads and changes
    while a remediation or re-parenting operation is in progress.

    The caller must already be inside an active transaction.
    """

    if not isinstance(shared, bool):
        raise ValueError("shared must be a boolean.")

    query = (
        ACQUIRE_SHARED_IDENTITY_MAPPING_LOCK_QUERY
        if shared
        else ACQUIRE_EXCLUSIVE_IDENTITY_MAPPING_LOCK_QUERY
    )

    connection.execute(
        query,
        {
            "lock_namespace": IDENTITY_MAPPING_LOCK_NAMESPACE,
            "lock_id": IDENTITY_MAPPING_LOCK_ID,
        },
    )


@contextmanager
def identity_mapping_lock(
    shared: bool = True,
    db_engine=None,
):
    """
    Hold an identity-mapping advisory lock for the duration
    of a database transaction.

    Use shared=True for duplicate-review workflows.
    Use shared=False for operations that change identity mappings.
    """

    if not isinstance(shared, bool):
        raise ValueError("shared must be a boolean.")

    if db_engine is None:
        from backend.database.connection import engine

        db_engine = engine

    with db_engine.connect() as connection:
        with connection.begin():
            acquire_identity_mapping_lock(
                connection=connection,
                shared=shared,
            )

            yield connection