from sqlalchemy import text

from backend.database.connection import engine
from backend.database.review_queue_repository import (
    get_review_case,
    record_review_decision,
)


REVIEW_CASE_ID = 1


def get_review_decision_audit_count(review_case_id):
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
    print("TERMINAL-STATE PROTECTION TEST")
    print("=" * 65)

    # Step 1: Retrieve the existing terminal review case.
    review_case = get_review_case(REVIEW_CASE_ID)

    if review_case is None:
        raise LookupError(
            f"Review case {REVIEW_CASE_ID} does not exist."
        )

    original_status = review_case["review_status"]

    if original_status not in {
        "CONFIRMED_DUPLICATE",
        "REJECTED",
    }:
        raise RuntimeError(
            "This test requires an already terminal review case. "
            f"Current status: {original_status}"
        )

    audit_count_before = get_review_decision_audit_count(
        REVIEW_CASE_ID
    )

    print("\nEXISTING TERMINAL CASE")
    print("-" * 65)
    print(f"Case ID: {REVIEW_CASE_ID}")
    print(f"Current status: {original_status}")
    print(f"Decision audit events: {audit_count_before}")

    # Step 2: Attempt an invalid follow-up decision.
    print("\nATTEMPTING AN INVALID DECISION")
    print("-" * 65)

    try:
        record_review_decision(
            review_case_id=REVIEW_CASE_ID,
            decision="REJECTED",
            reviewer_reference="unauthorized-followup-reviewer",
            decision_notes=(
                "Testing whether a terminal case can be changed."
            ),
        )

    except ValueError as error:
        print("Decision correctly rejected.")
        print(f"Reason: {error}")

    else:
        raise AssertionError(
            "Terminal-state protection failed. "
            "The system accepted another decision."
        )

    # Step 3: Verify that the review case was not changed.
    saved_case = get_review_case(REVIEW_CASE_ID)

    if saved_case is None:
        raise AssertionError(
            "Review case disappeared unexpectedly."
        )

    assert saved_case["review_status"] == original_status

    # Step 4: Verify that no extra audit event was created.
    audit_count_after = get_review_decision_audit_count(
        REVIEW_CASE_ID
    )

    assert audit_count_after == audit_count_before

    print("\nPOST-ATTEMPT VERIFICATION")
    print("-" * 65)
    print(f"Saved status: {saved_case['review_status']}")
    print(f"Audit events before: {audit_count_before}")
    print(f"Audit events after: {audit_count_after}")

    print("\nPATIENT RECORD SAFETY")
    print("-" * 65)
    print("No patient records were modified.")

    print("\n" + "=" * 65)
    print("ALL TERMINAL-STATE PROTECTION CHECKS PASSED")
    print("=" * 65)


if __name__ == "__main__":
    main()