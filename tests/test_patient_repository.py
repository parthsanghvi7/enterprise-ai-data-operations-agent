import pytest
from sqlalchemy import create_engine, text

from backend.investigation.patient_repository import fetch_candidate_patient_records


@pytest.fixture
def db_engine():
    """Create an isolated in-memory database for repository tests."""

    test_engine = create_engine("sqlite+pysqlite:///:memory:")

    with test_engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE patient_records (
                record_id INTEGER PRIMARY KEY,
                source_system_id INTEGER NOT NULL,
                source_patient_id TEXT NOT NULL,
                first_name TEXT,
                middle_name TEXT,
                last_name TEXT,
                date_of_birth DATE,
                gender TEXT,
                phone TEXT,
                email TEXT,
                address TEXT,
                city TEXT,
                state TEXT,
                postal_code TEXT,
                created_at TIMESTAMP,
                updated_at TIMESTAMP,
                UNIQUE(source_system_id, source_patient_id)
            )
        """))

    yield test_engine
    test_engine.dispose()


def insert_patient(
    db_engine,
    record_id,
    source_system_id,
    source_patient_id,
    first_name,
):
    """Insert a simple patient record into the test database."""

    with db_engine.begin() as connection:
        connection.execute(
            text("""
                INSERT INTO patient_records (
                    record_id,
                    source_system_id,
                    source_patient_id,
                    first_name
                )
                VALUES (
                    :record_id,
                    :source_system_id,
                    :source_patient_id,
                    :first_name
                )
            """),
            {
                "record_id": record_id,
                "source_system_id": source_system_id,
                "source_patient_id": source_patient_id,
                "first_name": first_name,
            },
        )


def make_candidate(patient_a, patient_b):
    """Build a candidate using source-qualified patient identities."""

    return {
        "patient_a": patient_a,
        "patient_b": patient_b,
    }


PATIENT_A = {
    "source_system_id": 1,
    "source_patient_id": "S1-00001",
}

PATIENT_B = {
    "source_system_id": 2,
    "source_patient_id": "S2-00001",
}


def test_fetches_both_patient_records(db_engine):
    """The repository should retrieve both requested patient records."""

    insert_patient(
        db_engine, 101, 1, "S1-00001", "Rahul"
    )
    insert_patient(
        db_engine, 202, 2, "S2-00001", "Rahul"
    )

    candidate = make_candidate(PATIENT_A, PATIENT_B)

    patient_a, patient_b = fetch_candidate_patient_records(
        candidate,
        db_engine=db_engine,
    )

    assert patient_a["record_id"] == 101
    assert patient_a["first_name"] == "Rahul"

    assert patient_b["record_id"] == 202
    assert patient_b["first_name"] == "Rahul"


def test_preserves_candidate_record_order(db_engine):
    """Returned records must follow candidate order, not database order."""

    # Insert patient B before patient A.
    insert_patient(
        db_engine, 202, 2, "S2-00001", "Rahul"
    )
    insert_patient(
        db_engine, 101, 1, "S1-00001", "Rahul"
    )

    candidate = make_candidate(PATIENT_A, PATIENT_B)

    patient_a, patient_b = fetch_candidate_patient_records(
        candidate,
        db_engine=db_engine,
    )

    assert patient_a["source_system_id"] == 1
    assert patient_a["source_patient_id"] == "S1-00001"

    assert patient_b["source_system_id"] == 2
    assert patient_b["source_patient_id"] == "S2-00001"


def test_raises_lookup_error_when_patient_is_missing(db_engine):
    """The repository should fail if either requested patient is absent."""

    insert_patient(
        db_engine, 101, 1, "S1-00001", "Rahul"
    )

    candidate = make_candidate(PATIENT_A, PATIENT_B)

    with pytest.raises(LookupError):
        fetch_candidate_patient_records(
            candidate,
            db_engine=db_engine,
        )


def test_rejects_incomplete_patient_identity(db_engine):
    """A patient identity must contain both source-qualified fields."""

    incomplete_patient = {
        "source_system_id": 1,
    }

    candidate = make_candidate(incomplete_patient, PATIENT_B)

    with pytest.raises(ValueError):
        fetch_candidate_patient_records(
            candidate,
            db_engine=db_engine,
        )


def test_rejects_identical_patient_identities(db_engine):
    """A candidate cannot compare a patient record with itself."""

    candidate = make_candidate(PATIENT_A, PATIENT_A)

    with pytest.raises(ValueError):
        fetch_candidate_patient_records(
            candidate,
            db_engine=db_engine,
        )


def test_repository_does_not_modify_patient_records(db_engine):
    """Fetching patient records must not change database contents."""

    insert_patient(
        db_engine, 101, 1, "S1-00001", "Rahul"
    )
    insert_patient(
        db_engine, 202, 2, "S2-00001", "Rahul"
    )

    with db_engine.connect() as connection:
        before = connection.execute(
            text("""
                SELECT record_id, source_system_id,
                       source_patient_id, first_name
                FROM patient_records
                ORDER BY record_id
            """)
        ).mappings().all()

    candidate = make_candidate(PATIENT_A, PATIENT_B)

    fetch_candidate_patient_records(
        candidate,
        db_engine=db_engine,
    )

    with db_engine.connect() as connection:
        after = connection.execute(
            text("""
                SELECT record_id, source_system_id,
                       source_patient_id, first_name
                FROM patient_records
                ORDER BY record_id
            """)
        ).mappings().all()

    assert [dict(row) for row in before] == [
        dict(row) for row in after
    ]


def test_patient_id_is_treated_as_a_parameter(db_engine):
    """SQL-like text in an ID must not change the query's meaning."""

    insert_patient(
        db_engine, 101, 1, "S1-00001", "Rahul"
    )
    insert_patient(
        db_engine, 202, 2, "S2-00001", "Rahul"
    )

    suspicious_patient = {
        "source_system_id": 1,
        "source_patient_id": "S1-00001' OR 1=1 --",
    }

    candidate = make_candidate(
        suspicious_patient,
        PATIENT_B,
    )

    with pytest.raises(LookupError):
        fetch_candidate_patient_records(
            candidate,
            db_engine=db_engine,
        )