import uuid

from sqlalchemy import text


def create_test_review_case(db_engine):
    """
    Create an isolated test review case with two dedicated synthetic
    patient records in different source systems.

    Each invocation creates a unique patient pair, including unique
    phone numbers and email addresses.
    """

    unique_suffix = uuid.uuid4().hex[:12]

    patient_a_source_system_id = 1
    patient_b_source_system_id = 2

    patient_a_source_patient_id = f"TEST-A-{unique_suffix}"
    patient_b_source_patient_id = f"TEST-B-{unique_suffix}"

    # Generate distinct, valid-looking 10-digit phone numbers.
    phone_number_base = int(unique_suffix, 16) % 1_000_000_000
    phone_a = f"9{phone_number_base:09d}"
    phone_b = f"9{(phone_number_base + 1) % 1_000_000_000:09d}"

    with db_engine.begin() as connection:

        source_system_query = text("""
            SELECT source_system_id
            FROM source_systems
            WHERE source_system_id IN (:source_a, :source_b)
        """)

        source_systems = connection.execute(
            source_system_query,
            {
                "source_a": patient_a_source_system_id,
                "source_b": patient_b_source_system_id,
            },
        ).scalars().all()

        if set(source_systems) != {
            patient_a_source_system_id,
            patient_b_source_system_id,
        }:
            raise RuntimeError(
                "Required source systems 1 and 2 do not both exist."
            )

        insert_patient_query = text("""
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
                'Test',
                'Fixture',
                'Patient',
                '1985-06-15',
                'Female',
                :phone,
                :email,
                'Test Address',
                'Mumbai',
                'Maharashtra',
                '400001'
            )
        """)

        connection.execute(
            insert_patient_query,
            {
                "source_system_id": patient_a_source_system_id,
                "source_patient_id": patient_a_source_patient_id,
                "phone": phone_a,
                "email": f"test-a-{unique_suffix}@example.test",
            },
        )

        connection.execute(
            insert_patient_query,
            {
                "source_system_id": patient_b_source_system_id,
                "source_patient_id": patient_b_source_patient_id,
                "phone": phone_b,
                "email": f"test-b-{unique_suffix}@example.test",
            },
        )

        insert_review_case_query = text("""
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
                1.0,
                'STRONG',
                1.0,
                '[]'::jsonb,
                '{"test_fixture": true}'::jsonb,
                'CONFIRMED_DUPLICATE'
            )
            RETURNING *
        """)

        result = connection.execute(
            insert_review_case_query,
            {
                "patient_a_source_system_id": patient_a_source_system_id,
                "patient_a_source_patient_id": patient_a_source_patient_id,
                "patient_b_source_system_id": patient_b_source_system_id,
                "patient_b_source_patient_id": patient_b_source_patient_id,
            },
        ).mappings().first()

        if result is None:
            raise RuntimeError(
                "Failed to create the synthetic test review case."
            )

        return dict(result)


def cleanup_test_review_case(db_engine, review_case):
    """
    Remove only the workflow and patient records created for one test case.

    Child audit records are deleted before their parent records to respect
    the database foreign-key constraints.
    """

    review_case_id = review_case["review_case_id"]

    patient_a_source_system_id = review_case[
        "patient_a_source_system_id"
    ]
    patient_a_source_patient_id = review_case[
        "patient_a_source_patient_id"
    ]

    patient_b_source_system_id = review_case[
        "patient_b_source_system_id"
    ]
    patient_b_source_patient_id = review_case[
        "patient_b_source_patient_id"
    ]

    with db_engine.begin() as connection:

        # Remove execution audit history before deleting proposals.
        connection.execute(
            text("""
                DELETE FROM remediation_execution_audit
                WHERE proposal_id IN (
                    SELECT proposal_id
                    FROM remediation_proposals
                    WHERE review_case_id = :review_case_id
                )
            """),
            {"review_case_id": review_case_id},
        )

        # Remove identity mappings before deleting proposals or patients.
        connection.execute(
            text("""
                DELETE FROM patient_identity_cross_references
                WHERE proposal_id IN (
                    SELECT proposal_id
                    FROM remediation_proposals
                    WHERE review_case_id = :review_case_id
                )
            """),
            {"review_case_id": review_case_id},
        )

        # Remove proposal audit history belonging to this review case.
        connection.execute(
            text("""
                DELETE FROM remediation_proposal_audit
                WHERE proposal_id IN (
                    SELECT proposal_id
                    FROM remediation_proposals
                    WHERE review_case_id = :review_case_id
                )
            """),
            {"review_case_id": review_case_id},
        )

        # Remove remediation proposals belonging to this review case.
        connection.execute(
            text("""
                DELETE FROM remediation_proposals
                WHERE review_case_id = :review_case_id
            """),
            {"review_case_id": review_case_id},
        )

        # Remove review audit history.
        connection.execute(
            text("""
                DELETE FROM duplicate_review_audit
                WHERE review_case_id = :review_case_id
            """),
            {"review_case_id": review_case_id},
        )

        # Remove the review case.
        connection.execute(
            text("""
                DELETE FROM duplicate_review_cases
                WHERE review_case_id = :review_case_id
                  AND investigation_report @> '{"test_fixture": true}'::jsonb
            """),
            {"review_case_id": review_case_id},
        )

        # Remove only the two dedicated test patient records.
        # Original synthetic patient IDs are never targeted.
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
            {
                "source_a": patient_a_source_system_id,
                "patient_a": patient_a_source_patient_id,
                "source_b": patient_b_source_system_id,
                "patient_b": patient_b_source_patient_id,
            },
        )