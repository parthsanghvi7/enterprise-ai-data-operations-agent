from backend.data_quality.matching import find_match_candidates
from backend.database.patient_identity_repository import (
    resolve_canonical_patient_identity,
    identity_mapping_lock,
)
from backend.investigation.patient_repository import (
    fetch_candidate_patient_records,
)
from backend.investigation.investigation_service import (
    build_investigation_report,
)
from backend.database.review_queue_repository import (
    create_review_case,
    get_review_case,
)


def _build_canonical_candidate(
    original_candidate: dict,
) -> dict:
    """
    Resolve both identities, fetch their canonical records,
    and recalculate matching evidence for the canonical pair.

    Returns the canonical candidate and resolution metadata.
    """

    # Step 1: Resolve both original source identities.
    resolution_a = resolve_canonical_patient_identity(
        original_candidate["patient_a"]
    )

    resolution_b = resolve_canonical_patient_identity(
        original_candidate["patient_b"]
    )

    canonical_a = resolution_a["canonical_identity"]
    canonical_b = resolution_b["canonical_identity"]

    resolution_details = {
        "patient_a": resolution_a,
        "patient_b": resolution_b,
    }

    # Step 2: Suppress identities already linked to the same golden patient.
    if canonical_a == canonical_b:
        return {
            "candidate": None,
            "patient_a": None,
            "patient_b": None,
            "resolution": resolution_details,
            "suppressed": True,
            "suppression_reason": (
                "Both source identities already resolve to the same "
                "canonical patient."
            ),
        }

    # Step 3: Cross-source matching is the current engine's scope.
    # If both canonical identities belong to the same source system,
    # the existing matching engine does not compare that pair.
    if (
        canonical_a["source_system_id"]
        == canonical_b["source_system_id"]
    ):
        return {
            "candidate": None,
            "resolution": resolution_details,
            "suppressed": True,
            "suppression_reason": (
                "Both canonical identities belong to the same source "
                "system. Same-source matching is not supported."
            ),
        }

    # Step 4: Fetch the actual canonical patient records from PostgreSQL.
    canonical_pair = {
        "patient_a": canonical_a,
        "patient_b": canonical_b,
    }

    patient_a, patient_b = fetch_candidate_patient_records(
        canonical_pair
    )

    # Step 5: Recalculate the match using only the canonical records.
    # Blocking is disabled because this is a specific pair already
    # identified by the original candidate-generation process.
    canonical_candidates = find_match_candidates(
        records=[patient_a, patient_b],
        use_blocking=False,
    )

    # The pair may no longer meet the configured score or
    # evidence-coverage thresholds.
    if not canonical_candidates:
        return {
            "candidate": None,
            "resolution": resolution_details,
            "suppressed": True,
            "suppression_reason": (
                "The canonical patient pair did not meet the "
                "configured matching thresholds after recalculation."
            ),
        }

    canonical_candidate = canonical_candidates[0]

    # Original blocking rules are valid only if the identities
    # have not changed. Never transfer blocking evidence from
    # one patient pair to a different canonical pair.
    identities_unchanged = (
        canonical_a == original_candidate["patient_a"]
        and canonical_b == original_candidate["patient_b"]
    )

    if identities_unchanged:
        canonical_candidate["blocking_rules"] = (
            original_candidate.get("blocking_rules", [])
        )

    return {
        "candidate": canonical_candidate,
        "resolution": resolution_details,
        "suppressed": False,
        "suppression_reason": None,
        "patient_a": patient_a,
        "patient_b": patient_b,
    }


def run_duplicate_review_workflow(
    records: list[dict],
    candidate_index: int = 0,
    reviewer_reference: str | None = None,
) -> dict:
    """
    Run one candidate through the canonical-aware duplicate review workflow.

    Steps:
    1. Generate original match candidates.
    2. Select one candidate.
    3. Resolve both patient identities to their canonical identities.
    4. Suppress already-resolved or unsupported pairs.
    5. Fetch canonical records and recalculate matching evidence.
    6. Build an investigation report.
    7. Create or retrieve a persistent review case.
    8. Retrieve the saved case for verification.

    This workflow does not modify patient records or identity mappings.
    """

    if not isinstance(records, list) or not records:
        raise ValueError("records must be a nonempty list.")

    if (
        isinstance(candidate_index, bool)
        or not isinstance(candidate_index, int)
        or candidate_index < 0
    ):
        raise ValueError("candidate_index must be a nonnegative integer.")

    # Step 1: Generate candidates from the original source records.
    candidates = find_match_candidates(records)

    if not candidates:
        return {
            "success": False,
            "message": "No match candidates were found.",
            "candidate_count": 0,
            "patient_records_modified": False,
        }

    # Step 2: Select the requested original candidate.
    if candidate_index >= len(candidates):
        raise IndexError(
            f"candidate_index {candidate_index} is out of range. "
            f"Found {len(candidates)} candidates."
        )

    original_candidate = candidates[candidate_index]

    with identity_mapping_lock(shared=True):
        # Step 3: Resolve identities and recalculate canonical evidence.
        canonical_result = _build_canonical_candidate(
            original_candidate
        )

        # Step 4: Return safely when the candidate should be suppressed.
        if canonical_result["suppressed"]:
            return {
                "success": True,
                "suppressed": True,
                "message": canonical_result["suppression_reason"],
                "suppression_reason": canonical_result["suppression_reason"],
                "candidate_count": len(candidates),
                "original_candidate": original_candidate,
                "selected_candidate": None,
                "identity_resolution": canonical_result["resolution"],
                "case_created": False,
                "review_case": None,
                "review_status": None,
                "patient_records_modified": False,
            }

        canonical_candidate = canonical_result["candidate"]

        # Step 5: Reuse the exact database records used during matching.
        patient_a = canonical_result["patient_a"]
        patient_b = canonical_result["patient_b"]

        investigation_report = build_investigation_report(
            candidate=canonical_candidate,
            patient_a=patient_a,
            patient_b=patient_b,
        )

        # Step 6: Create or retrieve the persistent canonical review case.
        creation_result = create_review_case(
            investigation_report=investigation_report,
            reviewer_reference=reviewer_reference,
        )

        review_case = creation_result["review_case"]

        # Step 7: Retrieve the saved case independently.
        saved_case = get_review_case(
            review_case["review_case_id"]
        )

        if saved_case is None:
            raise RuntimeError(
                "Review case was created but could not be retrieved."
            )

        return {
            "success": True,
            "suppressed": False,
            "candidate_count": len(candidates),
            "original_candidate": original_candidate,
            "selected_candidate": canonical_candidate,
            "identity_resolution": canonical_result["resolution"],
            "investigation_report": investigation_report,
            "case_created": creation_result["created"],
            "review_case": saved_case,
            "review_status": saved_case["review_status"],
            "patient_records_modified": False,
        }