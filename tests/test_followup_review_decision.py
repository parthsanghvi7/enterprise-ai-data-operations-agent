from sqlalchemy import text

from backend.database.connection import engine
from backend.database.review_queue_repository import get_review_case


REVIEW_CASE_ID = 1


def get_decision_audit_events(review_case_id):
    """
    Retrieve all human review decisions recorded
    for a particular review case.
    """

    query = text("""
        SELECT
            audit_id,
            event_type,
            previous_status,
            new_status,
            actor_reference,
            event_notes,
            event_details,
            created_at
        FROM duplicate_review_audit
        WHERE review_case_id = :review_case_id
          AND event_type = 'REVIEW_DECISION'
        ORDER BY created_at, audit_id
    """)

    with engine.connect() as connection:
        result = connection.execute(
            query,
            {"review_case_id": review_case_id},
        )

        return [
            dict(row)
            for row in result.mappings().all()
        ]


def main():
    print("=" * 65)
    print("FOLLOW-UP HUMAN REVIEW AUDIT VERIFICATION")
    print("=" * 65)

    # Step 1: Retrieve the existing review case.
    review_case = get_review_case(REVIEW_CASE_ID)

    if review_case is None:
        raise LookupError(
            f"Review case {REVIEW_CASE_ID} does not exist."
        )

    print("\nEXISTING REVIEW CASE")
    print("-" * 65)
    print(f"Case ID: {review_case['review_case_id']}")
    print(f"Current status: {review_case['review_status']}")

    # Step 2: Retrieve its decision audit history.
    audit_events = get_decision_audit_events(REVIEW_CASE_ID)

    if len(audit_events) != 2:
        raise AssertionError(
            f"Expected 2 review decisions, found {len(audit_events)}."
        )

    first_decision = audit_events[0]
    second_decision = audit_events[1]

    # Step 3: Verify the first decision.
    assert first_decision["previous_status"] == "PENDING_REVIEW"
    assert first_decision["new_status"] == "NEEDS_MORE_INFORMATION"

    assert (
        first_decision["actor_reference"]
        == "integration-test-reviewer"
    )

    assert (
        first_decision["event_details"]["decision"]
        == "NEEDS_MORE_INFORMATION"
    )

    # Step 4: Verify the follow-up decision.
    assert (
        second_decision["previous_status"]
        == "NEEDS_MORE_INFORMATION"
    )

    assert (
        second_decision["new_status"]
        == "CONFIRMED_DUPLICATE"
    )

    assert (
        second_decision["actor_reference"]
        == "senior-steward-001"
    )

    assert (
        second_decision["event_details"]["decision"]
        == "CONFIRMED_DUPLICATE"
    )

    assert second_decision["event_notes"]

    # Step 5: Verify the final persisted case status.
    assert review_case["review_status"] == "CONFIRMED_DUPLICATE"

    print("\nAUDIT HISTORY")
    print("-" * 65)

    for event in audit_events:
        print(f"Audit ID: {event['audit_id']}")
        print(f"Previous status: {event['previous_status']}")
        print(f"New status: {event['new_status']}")
        print(f"Reviewer: {event['actor_reference']}")
        print(f"Decision: {event['event_details']['decision']}")
        print(f"Notes: {event['event_notes']}")
        print()

    print("=" * 65)
    print("ALL AUDIT VERIFICATION CHECKS PASSED")
    print("=" * 65)

    print(f"Final review status: {review_case['review_status']}")
    print(f"Decision events verified: {len(audit_events)}")
    print("Database records modified: No")


if __name__ == "__main__":
    main()