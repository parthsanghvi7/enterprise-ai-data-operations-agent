import pytest
from sqlalchemy import create_engine, text
from uuid import uuid4

from backend.database.connection import engine as application_engine
from backend.database.review_queue_repository import (
    create_review_case,
    get_review_case,
    get_pending_review_cases,
    record_review_decision,
)


@pytest.fixture
def db_engine():
    """
    Create an isolated PostgreSQL schema for each test.

    The schema is removed after the test. Existing project tables
    and patient records are not touched.
    """

    schema_name = f"test_review_queue_{uuid4().hex}"

    with application_engine.begin() as connection:
        connection.execute(
            text(f'CREATE SCHEMA "{schema_name}"')
        )

    test_engine = create_engine(
        application_engine.url,
        connect_args={
            "options": f"-csearch_path={schema_name}"
        },
        pool_pre_ping=True,
    )

    try:
        with test_engine.begin() as connection:
            connection.execute(text("""
                CREATE TABLE duplicate_review_cases (
                    review_case_id BIGINT
                        GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

                    patient_a_source_system_id INTEGER NOT NULL,
                    patient_a_source_patient_id VARCHAR(100) NOT NULL,

                    patient_b_source_system_id INTEGER NOT NULL,
                    patient_b_source_patient_id VARCHAR(100) NOT NULL,

                    match_score NUMERIC(5, 4) NOT NULL,
                    classification VARCHAR(20) NOT NULL,
                    evidence_coverage NUMERIC(5, 4) NOT NULL,

                    blocking_rules JSONB NOT NULL,
                    investigation_report JSONB NOT NULL,

                    review_status VARCHAR(30) NOT NULL
                        DEFAULT 'PENDING_REVIEW',

                    reviewer_reference VARCHAR(150),
                    reviewed_at TIMESTAMPTZ,
                    decision_notes TEXT,

                    created_at TIMESTAMPTZ NOT NULL
                        DEFAULT CURRENT_TIMESTAMP,

                    updated_at TIMESTAMPTZ NOT NULL
                        DEFAULT CURRENT_TIMESTAMP,

                    CONSTRAINT uq_review_patient_pair UNIQUE (
                        patient_a_source_system_id,
                        patient_a_source_patient_id,
                        patient_b_source_system_id,
                        patient_b_source_patient_id
                    )
                )
            """))

            connection.execute(text("""
                CREATE TABLE duplicate_review_audit (
                    audit_id BIGINT
                        GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

                    review_case_id BIGINT NOT NULL
                        REFERENCES duplicate_review_cases(review_case_id)
                        ON DELETE RESTRICT,

                    event_type VARCHAR(30) NOT NULL,
                    previous_status VARCHAR(30),
                    new_status VARCHAR(30),
                    actor_reference VARCHAR(150),
                    event_notes TEXT,

                    event_details JSONB NOT NULL
                        DEFAULT '{}'::jsonb,

                    created_at TIMESTAMPTZ NOT NULL
                        DEFAULT CURRENT_TIMESTAMP
                )
            """))

        yield test_engine

    finally:
        test_engine.dispose()

        with application_engine.begin() as connection:
            connection.execute(
                text(f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE')
            )


@pytest.fixture
def investigation_report():
    """Return a valid investigation report for repository tests."""

    return {
        "patient_a": {
            "source_system_id": 1,
            "source_patient_id": "S1-TEST-001",
        },
        "patient_b": {
            "source_system_id": 3,
            "source_patient_id": "S3-TEST-001",
        },
        "match_score": 0.95,
        "classification": "STRONG",
        "evidence_coverage": 1.0,
        "blocking_rules": ["email", "phone"],
        "feature_evidence": {
            "name": {
                "similarity_score": 1.0,
                "status": "EXACT_AGREEMENT",
            }
        },
        "conflicting_features": [],
        "missing_features": [],
        "recommendation": "Prioritize for human review.",
        "review_status": "PENDING_REVIEW",
        "requires_human_approval": True,
    }


def fetch_audit_events(db_engine, review_case_id):
    """Retrieve audit events for a case in chronological order."""

    with db_engine.connect() as connection:
        results = connection.execute(
            text("""
                SELECT *
                FROM duplicate_review_audit
                WHERE review_case_id = :review_case_id
                ORDER BY audit_id
            """),
            {"review_case_id": review_case_id},
        ).mappings().all()

    return [dict(row) for row in results]


def test_creates_review_case_and_initial_audit(
    db_engine,
    investigation_report,
):
    result = create_review_case(
        investigation_report,
        reviewer_reference="steward-001",
        db_engine=db_engine,
    )

    assert result["created"] is True

    case = result["review_case"]

    assert case["review_case_id"] > 0
    assert case["review_status"] == "PENDING_REVIEW"
    assert float(case["match_score"]) == pytest.approx(0.95)

    audit_events = fetch_audit_events(
        db_engine,
        case["review_case_id"],
    )

    assert len(audit_events) == 1
    assert audit_events[0]["event_type"] == "CASE_CREATED"
    assert audit_events[0]["new_status"] == "PENDING_REVIEW"


def test_duplicate_submission_does_not_create_another_case(
    db_engine,
    investigation_report,
):
    first_result = create_review_case(
        investigation_report,
        db_engine=db_engine,
    )

    reversed_report = {
        **investigation_report,
        "patient_a": investigation_report["patient_b"],
        "patient_b": investigation_report["patient_a"],
    }

    second_result = create_review_case(
        reversed_report,
        db_engine=db_engine,
    )

    assert first_result["created"] is True
    assert second_result["created"] is False

    assert (
        first_result["review_case"]["review_case_id"]
        == second_result["review_case"]["review_case_id"]
    )

    audit_events = fetch_audit_events(
        db_engine,
        first_result["review_case"]["review_case_id"],
    )

    assert len(audit_events) == 1


def test_retrieves_review_case_by_id(
    db_engine,
    investigation_report,
):
    created = create_review_case(
        investigation_report,
        db_engine=db_engine,
    )

    review_case_id = created["review_case"]["review_case_id"]

    retrieved = get_review_case(
        review_case_id,
        db_engine=db_engine,
    )

    assert retrieved["review_case_id"] == review_case_id
    assert retrieved["review_status"] == "PENDING_REVIEW"


def test_retrieves_pending_review_cases(
    db_engine,
    investigation_report,
):
    created = create_review_case(
        investigation_report,
        db_engine=db_engine,
    )

    pending_cases = get_pending_review_cases(
        db_engine=db_engine,
    )

    assert len(pending_cases) == 1
    assert (
        pending_cases[0]["review_case_id"]
        == created["review_case"]["review_case_id"]
    )


def test_records_human_review_decision(
    db_engine,
    investigation_report,
):
    created = create_review_case(
        investigation_report,
        db_engine=db_engine,
    )

    review_case_id = created["review_case"]["review_case_id"]

    result = record_review_decision(
        review_case_id=review_case_id,
        decision="CONFIRMED_DUPLICATE",
        reviewer_reference="steward-001",
        decision_notes="Reviewed all available evidence.",
        db_engine=db_engine,
    )

    assert (
        result["review_case"]["review_status"]
        == "CONFIRMED_DUPLICATE"
    )

    assert (
        result["review_case"]["reviewer_reference"]
        == "steward-001"
    )

    audit = result["audit_event"]

    assert audit["event_type"] == "REVIEW_DECISION"
    assert audit["previous_status"] == "PENDING_REVIEW"
    assert audit["new_status"] == "CONFIRMED_DUPLICATE"


def test_rejects_invalid_review_decision(
    db_engine,
    investigation_report,
):
    created = create_review_case(
        investigation_report,
        db_engine=db_engine,
    )

    review_case_id = created["review_case"]["review_case_id"]

    with pytest.raises(ValueError):
        record_review_decision(
            review_case_id=review_case_id,
            decision="AUTO_MERGE",
            reviewer_reference="steward-001",
            db_engine=db_engine,
        )

    case = get_review_case(
        review_case_id,
        db_engine=db_engine,
    )

    assert case["review_status"] == "PENDING_REVIEW"

    audit_events = fetch_audit_events(
        db_engine,
        review_case_id,
    )

    assert len(audit_events) == 1


def test_prevents_decision_on_terminal_case(
    db_engine,
    investigation_report,
):
    created = create_review_case(
        investigation_report,
        db_engine=db_engine,
    )

    review_case_id = created["review_case"]["review_case_id"]

    record_review_decision(
        review_case_id=review_case_id,
        decision="REJECTED",
        reviewer_reference="steward-001",
        db_engine=db_engine,
    )

    with pytest.raises(ValueError):
        record_review_decision(
            review_case_id=review_case_id,
            decision="CONFIRMED_DUPLICATE",
            reviewer_reference="steward-002",
            db_engine=db_engine,
        )

    case = get_review_case(
        review_case_id,
        db_engine=db_engine,
    )

    assert case["review_status"] == "REJECTED"

    audit_events = fetch_audit_events(
        db_engine,
        review_case_id,
    )

    assert len(audit_events) == 2


def test_allows_further_decision_after_more_information(
    db_engine,
    investigation_report,
):
    created = create_review_case(
        investigation_report,
        db_engine=db_engine,
    )

    review_case_id = created["review_case"]["review_case_id"]

    record_review_decision(
        review_case_id=review_case_id,
        decision="NEEDS_MORE_INFORMATION",
        reviewer_reference="steward-001",
        decision_notes="Verify the contact details.",
        db_engine=db_engine,
    )

    result = record_review_decision(
        review_case_id=review_case_id,
        decision="CONFIRMED_DUPLICATE",
        reviewer_reference="steward-002",
        decision_notes="Additional evidence reviewed.",
        db_engine=db_engine,
    )

    assert (
        result["review_case"]["review_status"]
        == "CONFIRMED_DUPLICATE"
    )

    audit_events = fetch_audit_events(
        db_engine,
        review_case_id,
    )

    assert len(audit_events) == 3

    assert audit_events[1]["new_status"] == "NEEDS_MORE_INFORMATION"
    assert audit_events[2]["previous_status"] == "NEEDS_MORE_INFORMATION"
    assert audit_events[2]["new_status"] == "CONFIRMED_DUPLICATE"


def test_case_creation_rolls_back_if_audit_insert_fails(
    db_engine,
    investigation_report,
):
    with db_engine.begin() as connection:
        connection.execute(text("""
            CREATE FUNCTION fail_audit_insert()
            RETURNS TRIGGER
            LANGUAGE plpgsql
            AS $$
            BEGIN
                RAISE EXCEPTION 'Simulated audit failure';
            END;
            $$
        """))

        connection.execute(text("""
            CREATE TRIGGER test_fail_audit_insert
            BEFORE INSERT ON duplicate_review_audit
            FOR EACH ROW
            EXECUTE FUNCTION fail_audit_insert()
        """))

    with pytest.raises(Exception, match="Simulated audit failure"):
        create_review_case(
            investigation_report,
            db_engine=db_engine,
        )

    with db_engine.connect() as connection:
        case_count = connection.execute(
            text("SELECT COUNT(*) FROM duplicate_review_cases")
        ).scalar_one()

        audit_count = connection.execute(
            text("SELECT COUNT(*) FROM duplicate_review_audit")
        ).scalar_one()

    assert case_count == 0
    assert audit_count == 0


def test_rejects_report_without_human_approval(
    db_engine,
    investigation_report,
):
    invalid_report = {
        **investigation_report,
        "requires_human_approval": False,
    }

    with pytest.raises(ValueError):
        create_review_case(
            invalid_report,
            db_engine=db_engine,
        )


def test_rejects_same_patient_twice(
    db_engine,
    investigation_report,
):
    invalid_report = {
        **investigation_report,
        "patient_b": investigation_report["patient_a"],
    }

    with pytest.raises(ValueError):
        create_review_case(
            invalid_report,
            db_engine=db_engine,
        )