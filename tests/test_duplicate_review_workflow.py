from backend.data_quality.matching import find_match_candidates
from backend.workflows.duplicate_review_workflow import run_duplicate_review_workflow

from backend.database.connection import engine
from sqlalchemy import text


def load_patient_records():
    """Load all synthetic patient records from PostgreSQL."""

    query = text("""
        SELECT
            source_system_id,
            source_patient_id,
            first_name,
            middle_name,
            last_name,
            date_of_birth,
            gender,
            phone,
            email
        FROM patient_records
    """)

    with engine.connect() as connection:
        return [
            dict(row)
            for row in connection.execute(query).mappings().all()
        ]


def main():
    records = load_patient_records()

    print("=" * 65)
    print("DUPLICATE REVIEW WORKFLOW INTEGRATION TEST")
    print("=" * 65)

    print(f"Loaded patient records: {len(records)}")

    # Verify the known genuine duplicate is present.
    candidates = find_match_candidates(records)

    target_pair = {
        (1, "S1-00041"),
        (3, "S3-00256"),
    }

    selected_index = next(
        (
            index
            for index, candidate in enumerate(candidates)
            if {
                (
                    candidate["patient_a"]["source_system_id"],
                    candidate["patient_a"]["source_patient_id"],
                ),
                (
                    candidate["patient_b"]["source_system_id"],
                    candidate["patient_b"]["source_patient_id"],
                ),
            } == target_pair
        ),
        None,
    )

    if selected_index is None:
        raise RuntimeError(
            "The expected genuine duplicate was not found."
        )

    # Capture patient record count before the workflow.
    with engine.connect() as connection:
        before_records = [
            dict(row)
            for row in connection.execute(
                text("""
                    SELECT *
                    FROM patient_records
                    ORDER BY source_system_id, source_patient_id
                """)
            ).mappings().all()
        ]

    before_count = len(before_records)

    result = run_duplicate_review_workflow(
        records=records,
        candidate_index=selected_index,
        reviewer_reference="integration-test",
    )

    # Display results.
    print("\nWORKFLOW RESULT")
    print("-" * 65)
    print("Success:", result["success"])
    print("Candidates found:", result["candidate_count"])
    print("Case created:", result["case_created"])

    candidate = result["selected_candidate"]

    print("\nSELECTED CANDIDATE")
    print("-" * 65)
    print("Patient A:", candidate["patient_a"])
    print("Patient B:", candidate["patient_b"])
    print("Match score:", candidate["match_score"])
    print("Classification:", candidate["classification"])

    case = result["review_case"]

    print("\nPERSISTED REVIEW CASE")
    print("-" * 65)
    print("Review case ID:", case["review_case_id"])
    print("Review status:", result["review_status"])
    print("Human approval required:",
          result["investigation_report"]["requires_human_approval"])
    print("Patient records modified:",
          result["patient_records_modified"])

    # Verify that patient records were not changed in count.
    with engine.connect() as connection:
        after_records = [
            dict(row)
            for row in connection.execute(
                text("""
                    SELECT *
                    FROM patient_records
                    ORDER BY source_system_id, source_patient_id
                """)
            ).mappings().all()
        ]

    after_count = len(after_records)

    print("\nSAFETY VERIFICATION")
    print("-" * 65)
    print("Patient count before:", before_count)
    print("Patient count after:", after_count)
    print("Patient records unchanged:", before_records == after_records)

    assert result["success"] is True
    assert before_count == after_count
    assert before_records == after_records
    assert result["patient_records_modified"] is False
    assert case["review_case_id"] is not None
    assert result["review_status"] == case["review_status"]

    print("\nINTEGRATION TEST PASSED")


if __name__ == "__main__":
    main()