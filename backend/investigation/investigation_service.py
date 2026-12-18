from datetime import date, datetime

from backend.data_quality.normalization import normalize_patient_record


FEATURE_DISPLAY_NAMES = {
    "name": "Patient name",
    "date_of_birth": "Date of birth",
    "phone": "Phone number",
    "email": "Email address",
    "gender": "Gender",
}


def _format_value(value) -> str | None:
    """Convert a record attribute into a readable report value."""

    if value is None:
        return None

    if isinstance(value, (date, datetime)):
        return value.isoformat()

    formatted_value = str(value).strip()

    return formatted_value if formatted_value else None


def _get_patient_name(patient: dict) -> str | None:
    """Build a readable patient name from available name fields."""

    name_parts = [
        patient.get("first_name"),
        patient.get("middle_name"),
        patient.get("last_name"),
    ]

    name = " ".join(
        str(part).strip()
        for part in name_parts
        if part and str(part).strip()
    )

    return name or None


def _get_patient_identity(patient: dict) -> dict:
    """Return the source-qualified identity of a patient record."""

    source_system_id = patient.get("source_system_id")
    source_patient_id = patient.get("source_patient_id")

    if source_system_id is None or not source_patient_id:
        raise ValueError(
            "Patient records must contain source_system_id "
            "and source_patient_id."
        )

    return {
        "source_system_id": source_system_id,
        "source_patient_id": source_patient_id,
    }


def _get_feature_values(patient_a: dict, patient_b: dict) -> dict:
    """Extract original and normalized values for investigation."""

    return {
        "name": (
            _get_patient_name(patient_a),
            _get_patient_name(patient_b),
        ),
        "date_of_birth": (
            _format_value(patient_a.get("date_of_birth")),
            _format_value(patient_b.get("date_of_birth")),
        ),
        "phone": (
            _format_value(patient_a.get("phone")),
            _format_value(patient_b.get("phone")),
        ),
        "email": (
            _format_value(patient_a.get("email")),
            _format_value(patient_b.get("email")),
        ),
        "gender": (
            _format_value(patient_a.get("gender")),
            _format_value(patient_b.get("gender")),
        ),
    }


def _classify_evidence(feature_score: float | None) -> str:
    """Describe the agreement represented by a feature score."""

    if feature_score is None:
        return "UNAVAILABLE"

    if feature_score == 1.0:
        return "EXACT_AGREEMENT"

    if feature_score >= 0.65:
        return "PARTIAL_AGREEMENT"

    return "CONFLICT"


def _build_recommendation(
    classification: str,
    conflicts: list,
    missing_features: list,
) -> str:
    """Generate a deterministic recommendation for human review."""

    if classification == "STRONG":
        recommendation = (
            "Prioritize this pair for data-steward review. "
            "The matching engine classified it as a strong candidate."
        )

    elif classification == "POSSIBLE":
        recommendation = (
            "Review this pair manually. The records show possible "
            "similarity but require further investigation."
        )

    elif classification == "WEAK":
        recommendation = (
            "Treat this pair as a low-confidence candidate. "
            "Additional evidence is recommended before making a decision."
        )

    else:
        recommendation = (
            "This pair did not meet the configured matching threshold."
        )

    if conflicts:
        recommendation += (
            f" Review the {len(conflicts)} conflicting attribute(s) "
            "carefully."
        )

    if missing_features:
        recommendation += (
            f" {len(missing_features)} attribute(s) have unavailable "
            "evidence."
        )

    recommendation += (
        " This is an investigation recommendation, not an identity "
        "confirmation. Human approval is required."
    )

    return recommendation


def build_investigation_report(
    candidate: dict,
    patient_a: dict,
    patient_b: dict,
) -> dict:
    """
    Build an evidence-based investigation report for a match candidate.

    Original values and normalized values are both included.
    Matching evidence is interpreted using the candidate's feature scores.

    This function does not confirm patient identity or modify records.
    """

    if not isinstance(candidate, dict):
        raise TypeError("candidate must be a dictionary.")

    if not isinstance(patient_a, dict) or not isinstance(patient_b, dict):
        raise TypeError("Both patient records must be dictionaries.")

    identity_a = _get_patient_identity(patient_a)
    identity_b = _get_patient_identity(patient_b)

    candidate_a = candidate.get("patient_a")
    candidate_b = candidate.get("patient_b")

    if not isinstance(candidate_a, dict) or not isinstance(
        candidate_b, dict
    ):
        raise ValueError(
            "Candidate must contain patient_a and patient_b identities."
        )

    candidate_identity_values = [
        candidate_a.get("source_system_id"),
        candidate_a.get("source_patient_id"),
        candidate_b.get("source_system_id"),
        candidate_b.get("source_patient_id"),
    ]

    if any(value is None or value == "" for value in candidate_identity_values):
        raise ValueError("Candidate contains an incomplete patient identity.")

    supplied_identities = {
        (
            identity_a["source_system_id"],
            identity_a["source_patient_id"],
        ),
        (
            identity_b["source_system_id"],
            identity_b["source_patient_id"],
        ),
    }

    candidate_identities = {
        (
            candidate_a["source_system_id"],
            candidate_a["source_patient_id"],
        ),
        (
            candidate_b["source_system_id"],
            candidate_b["source_patient_id"],
        ),
    }

    if supplied_identities != candidate_identities:
        raise ValueError(
            "The supplied patient records do not match the candidate pair."
        )

    feature_scores = candidate.get("feature_scores")

    if not isinstance(feature_scores, dict):
        raise ValueError("Candidate must contain feature_scores.")

    # Reuse the exact normalization logic used by the matching engine.
    normalized_a = normalize_patient_record(patient_a)
    normalized_b = normalize_patient_record(patient_b)

    original_values = _get_feature_values(patient_a, patient_b)
    normalized_values = _get_feature_values(
        normalized_a,
        normalized_b,
    )

    feature_evidence = {}
    conflicts = []
    missing_features = []

    for feature, display_name in FEATURE_DISPLAY_NAMES.items():
        if feature not in feature_scores:
            raise ValueError(
                f"Candidate is missing the '{feature}' feature score."
            )

        score = feature_scores[feature]

        if score is not None and (
            not isinstance(score, (int, float))
            or not 0 <= score <= 1
        ):
            raise ValueError(
                f"Invalid feature score for '{feature}'."
            )

        original_a, original_b = original_values[feature]
        normalized_a_value, normalized_b_value = (
            normalized_values[feature]
        )

        evidence_status = _classify_evidence(score)

        feature_evidence[feature] = {
            "display_name": display_name,
            "patient_a_value": original_a,
            "patient_b_value": original_b,
            "normalized_patient_a_value": normalized_a_value,
            "normalized_patient_b_value": normalized_b_value,
            "patient_a_quality": normalized_a["field_quality"].get(
                feature if feature != "name" else "full_name"
            ),
            "patient_b_quality": normalized_b["field_quality"].get(
                feature if feature != "name" else "full_name"
            ),
            "similarity_score": score,
            "status": evidence_status,
        }

        if evidence_status == "CONFLICT":
            conflicts.append(feature)

        elif evidence_status == "UNAVAILABLE":
            missing_features.append(feature)

    classification = candidate.get("classification")

    if classification not in {
        "WEAK",
        "POSSIBLE",
        "STRONG",
        "BELOW_THRESHOLD",
    }:
        raise ValueError("Candidate has an invalid classification.")

    recommendation = _build_recommendation(
        classification=classification,
        conflicts=conflicts,
        missing_features=missing_features,
    )

    return {
        "patient_a": identity_a,
        "patient_b": identity_b,
        "match_score": candidate.get("match_score"),
        "classification": classification,
        "evidence_coverage": candidate.get("evidence_coverage"),
        "blocking_rules": candidate.get("blocking_rules", []),
        "feature_evidence": feature_evidence,
        "conflicting_features": conflicts,
        "missing_features": missing_features,
        "recommendation": recommendation,
        "review_status": "PENDING_REVIEW",
        "requires_human_approval": True,
    }


def build_database_investigation_report(candidate: dict) -> dict:
    """
    Retrieve both candidate records from PostgreSQL and build a report.
    """

    from backend.investigation.patient_repository import (
        fetch_candidate_patient_records,
    )

    patient_a, patient_b = fetch_candidate_patient_records(candidate)

    return build_investigation_report(
        candidate=candidate,
        patient_a=patient_a,
        patient_b=patient_b,
    )