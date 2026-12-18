from sqlalchemy import text

from backend.database.connection import engine
from backend.database.review_queue_repository import get_review_case, record_review_decision


REVIEW_CASE_ID = 1


def get_review_decision_audit_count(review_case_id):
    """Count review-decision audit events for a case."""

    query = text("""
        SELECT COUNT(*)
        FROM duplicate_review_audit
        WHERE review_case_id = :review_case_id
          AND event_type = 'REVIEW_DECISION'
    """)

    with engine.connect() as connection:
        return connection.execute(
            query,
            {"review_case_id": review_case_id},
        ).scalar_one()


def main():
    print("=" * 65)
    print("HUMAN REVIEW DECISION INTEGRATION TEST")
    print("=" * 65)

    # Step 1: Retrieve the existing review case.
    review_case = get_review_case(REVIEW_CASE_ID)

    if review_case is None:
        raise LookupError(
            f"Review case {REVIEW_CASE_ID} does not exist."
        )

    print("\nEXISTING REVIEW CASE")
    print("-" * 65)
    print("Review case ID:", review_case["review_case_id"])
    print("Current status:", review_case["review_status"])

    audit_count_before = get_review_decision_audit_count(
        REVIEW_CASE_ID
    )

    # Step 2: Record a reviewer decision.
    # This conditional makes the integration script safe to rerun.
    if review_case["review_status"] == "PENDING_REVIEW":

        result = record_review_decision(
            review_case_id=REVIEW_CASE_ID,
            decision="NEEDS_MORE_INFORMATION",
            reviewer_reference="integration-test-reviewer",
            decision_notes=(
                "Additional evidence is required before "
                "confirming this patient match."
            ),
        )

        updated_case = result["review_case"]
        audit_event = result["audit_event"]

        decision_recorded = True

        print("\nREVIEW DECISION RECORDED")
        print("-" * 65)
        print("Decision:", updated_case["review_status"])
        print("Reviewer:", updated_case["reviewer_reference"])
        print("Audit event:", audit_event["event_type"])

    elif review_case["review_status"] == "NEEDS_MORE_INFORMATION":

        updated_case = review_case
        decision_recorded = False

        print("\nREVIEW DECISION ALREADY RECORDED")
        print("-" * 65)
        print("The case already needs more information.")
        print("No additional audit event was created.")

    else:
        raise RuntimeError(
            "This integration test expects a case in "
            "PENDING_REVIEW or NEEDS_MORE_INFORMATION status. "
            f"Current status: {review_case['review_status']}"
        )

    # Step 3: Independently retrieve the updated case.
    saved_case = get_review_case(REVIEW_CASE_ID)

    if saved_case is None:
        raise RuntimeError(
            "Review case could not be retrieved after decision."
        )

    audit_count_after = get_review_decision_audit_count(
        REVIEW_CASE_ID
    )

    print("\nPERSISTED REVIEW CASE")
    print("-" * 65)
    print("Review case ID:", saved_case["review_case_id"])
    print("Final status:", saved_case["review_status"])
    print("Reviewer:", saved_case["reviewer_reference"])
    print("Decision notes:", saved_case["decision_notes"])
    print("Decision timestamp:", saved_case["reviewed_at"])

    print("\nAUDIT VERIFICATION")
    print("-" * 65)
    print("Audit events before:", audit_count_before)
    print("Audit events after:", audit_count_after)

    # Step 4: Verify the expected state and audit behavior.
    assert saved_case["review_status"] == "NEEDS_MORE_INFORMATION"
    assert saved_case["reviewer_reference"] == (
        "integration-test-reviewer"
    )
    assert saved_case["decision_notes"] is not None

    if decision_recorded:
        assert audit_count_after == audit_count_before + 1
    else:
        assert audit_count_after == audit_count_before

    print("\nHUMAN REVIEW DECISION TEST PASSED")


if __name__ == "__main__":
    main()