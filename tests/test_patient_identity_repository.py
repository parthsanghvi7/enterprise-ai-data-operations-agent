import pytest

from sqlalchemy import text

from backend.database.connection import engine
from backend.database.remediation_repository import (
    create_remediation_proposal,
)
from backend.database.patient_identity_repository import (
    resolve_canonical_patient_identity,
)
from tests.remediation_test_helpers import (
    create_test_review_case,
    cleanup_test_review_case,
)


TEST_CREATOR = "pytest-identity-resolver"


@pytest.fixture
def identity_context(request):
    """Create an isolated patient pair and remediation proposal."""

    review_case = create_test_review_case(engine)

    request.addfinalizer(
        lambda: cleanup_test_review_case(engine, review_case)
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

    proposal_result = create_remediation_proposal(
        review_case_id=review_case["review_case_id"],
        survivor_identity=identity_a,
        created_by=TEST_CREATOR,
        proposal_version=1,
        db_engine=engine,
    )

    return {
        "review_case": review_case,
        "proposal": proposal_result["proposal"],
        "identity_a": identity_a,
        "identity_b": identity_b,
    }


def insert_identity_mapping(
    *,
    source_identity,
    golden_identity,
    proposal_id,
    relationship_type,
):
    """Insert one test cross-reference row."""

    with engine.begin() as connection:
        result = connection.execute(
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
                    :relationship_type,
                    :created_by
                )
                RETURNING cross_reference_id
            """),
            {
                "source_system_id": source_identity["source_system_id"],
                "source_patient_id": source_identity["source_patient_id"],
                "golden_source_system_id": golden_identity[
                    "source_system_id"
                ],
                "golden_source_patient_id": golden_identity[
                    "source_patient_id"
                ],
                "proposal_id": proposal_id,
                "relationship_type": relationship_type,
                "created_by": TEST_CREATOR,
            },
        )

        return result.scalar_one()


def get_mapping_count(identity):
    """Count mappings for a source-qualified identity."""

    with engine.connect() as connection:
        return connection.execute(
            text("""
                SELECT COUNT(*)
                FROM patient_identity_cross_references
                WHERE source_system_id = :source_system_id
                  AND source_patient_id = :source_patient_id
            """),
            identity,
        ).scalar_one()


# ============================================================
# SUCCESSFUL RESOLUTION
# ============================================================

def test_unmapped_identity_resolves_to_itself(identity_context):
    identity = identity_context["identity_a"]

    result = resolve_canonical_patient_identity(
        identity,
        db_engine=engine,
    )

    assert result == {
        "source_identity": identity,
        "canonical_identity": identity,
        "resolution_status": "UNMAPPED",
        "relationship_type": None,
        "cross_reference_id": None,
        "proposal_id": None,
    }


def test_golden_identity_resolves_to_itself(identity_context):
    identity = identity_context["identity_a"]
    proposal_id = identity_context["proposal"]["proposal_id"]

    cross_reference_id = insert_identity_mapping(
        source_identity=identity,
        golden_identity=identity,
        proposal_id=proposal_id,
        relationship_type="GOLDEN",
    )

    result = resolve_canonical_patient_identity(
        identity,
        db_engine=engine,
    )

    assert result["source_identity"] == identity
    assert result["canonical_identity"] == identity
    assert result["resolution_status"] == "GOLDEN"
    assert result["relationship_type"] == "GOLDEN"
    assert result["cross_reference_id"] == cross_reference_id
    assert result["proposal_id"] == proposal_id


def test_alias_resolves_to_its_golden_identity(identity_context):
    identity_a = identity_context["identity_a"]
    identity_b = identity_context["identity_b"]
    proposal_id = identity_context["proposal"]["proposal_id"]

    golden_cross_reference_id = insert_identity_mapping(
        source_identity=identity_a,
        golden_identity=identity_a,
        proposal_id=proposal_id,
        relationship_type="GOLDEN",
    )

    alias_cross_reference_id = insert_identity_mapping(
        source_identity=identity_b,
        golden_identity=identity_a,
        proposal_id=proposal_id,
        relationship_type="ALIAS",
    )

    result = resolve_canonical_patient_identity(
        identity_b,
        db_engine=engine,
    )

    assert result["source_identity"] == identity_b
    assert result["canonical_identity"] == identity_a
    assert result["resolution_status"] == "ALIAS"
    assert result["relationship_type"] == "ALIAS"
    assert result["cross_reference_id"] == alias_cross_reference_id
    assert result["proposal_id"] == proposal_id
    assert result["golden_cross_reference_id"] == (
        golden_cross_reference_id
    )
    assert result["golden_proposal_id"] == proposal_id


# ============================================================
# INVALID MAPPING DETECTION
# ============================================================

def test_alias_without_golden_mapping_is_rejected(identity_context):
    identity_a = identity_context["identity_a"]
    identity_b = identity_context["identity_b"]
    proposal_id = identity_context["proposal"]["proposal_id"]

    # Patient B points to A, but A has no GOLDEN mapping.
    insert_identity_mapping(
        source_identity=identity_b,
        golden_identity=identity_a,
        proposal_id=proposal_id,
        relationship_type="ALIAS",
    )

    with pytest.raises(
        RuntimeError,
        match="canonical target has no identity cross-reference",
    ):
        resolve_canonical_patient_identity(
            identity_b,
            db_engine=engine,
        )


def test_alias_pointing_to_another_alias_is_rejected(identity_context):
    identity_a = identity_context["identity_a"]
    identity_b = identity_context["identity_b"]
    proposal_id = identity_context["proposal"]["proposal_id"]

    # Construct an invalid two-node alias cycle.
    # Both rows satisfy the database's individual ALIAS constraints,
    # but neither identity is a GOLDEN self-reference.
    insert_identity_mapping(
        source_identity=identity_a,
        golden_identity=identity_b,
        proposal_id=proposal_id,
        relationship_type="ALIAS",
    )

    insert_identity_mapping(
        source_identity=identity_b,
        golden_identity=identity_a,
        proposal_id=proposal_id,
        relationship_type="ALIAS",
    )

    with pytest.raises(
        RuntimeError,
        match="canonical target is not a GOLDEN identity",
    ):
        resolve_canonical_patient_identity(
            identity_a,
            db_engine=engine,
        )


# ============================================================
# INPUT VALIDATION
# ============================================================

@pytest.mark.parametrize(
    "invalid_identity",
    [
        None,
        "not-a-dictionary",
        {},
        {"source_system_id": 0, "source_patient_id": "PATIENT-1"},
        {"source_system_id": -1, "source_patient_id": "PATIENT-1"},
        {"source_system_id": True, "source_patient_id": "PATIENT-1"},
        {"source_system_id": "1", "source_patient_id": "PATIENT-1"},
        {"source_system_id": 1, "source_patient_id": ""},
        {"source_system_id": 1, "source_patient_id": "   "},
        {"source_system_id": 1, "source_patient_id": None},
    ],
)
def test_invalid_identities_are_rejected(invalid_identity):
    with pytest.raises((TypeError, ValueError)):
        resolve_canonical_patient_identity(
            invalid_identity,
            db_engine=engine,
        )


# ============================================================
# READ-ONLY GUARANTEE
# ============================================================

def test_resolution_does_not_modify_identity_mappings(identity_context):
    identity_a = identity_context["identity_a"]
    identity_b = identity_context["identity_b"]
    proposal_id = identity_context["proposal"]["proposal_id"]

    insert_identity_mapping(
        source_identity=identity_a,
        golden_identity=identity_a,
        proposal_id=proposal_id,
        relationship_type="GOLDEN",
    )

    insert_identity_mapping(
        source_identity=identity_b,
        golden_identity=identity_a,
        proposal_id=proposal_id,
        relationship_type="ALIAS",
    )

    count_before_a = get_mapping_count(identity_a)
    count_before_b = get_mapping_count(identity_b)

    resolve_canonical_patient_identity(
        identity_b,
        db_engine=engine,
    )

    count_after_a = get_mapping_count(identity_a)
    count_after_b = get_mapping_count(identity_b)

    assert count_after_a == count_before_a
    assert count_after_b == count_before_b