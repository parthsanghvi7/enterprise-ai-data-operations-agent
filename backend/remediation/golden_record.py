import re
from datetime import date, datetime


GOLDEN_RECORD_FIELDS = (
    "first_name",
    "middle_name",
    "last_name",
    "date_of_birth",
    "gender",
    "phone",
    "email",
    "address",
    "city",
    "state",
    "postal_code",
)


def validate_patient_identity(patient, label):
    """Validate a source-qualified patient identity."""

    if not isinstance(patient, dict):
        raise ValueError(f"{label} must be a dictionary.")

    source_system_id = patient.get("source_system_id")
    source_patient_id = patient.get("source_patient_id")

    if (
        isinstance(source_system_id, bool)
        or not isinstance(source_system_id, int)
        or source_system_id <= 0
    ):
        raise ValueError(f"{label} source_system_id must be a positive integer.")

    if (
        not isinstance(source_patient_id, str)
        or not source_patient_id.strip()
    ):
        raise ValueError(f"{label} source_patient_id must be a nonempty string.")


def get_patient_identity(patient):
    """Return the source-qualified identity of a patient."""

    return {
        "source_system_id": patient["source_system_id"],
        "source_patient_id": patient["source_patient_id"],
    }


def is_missing(value):
    """Treat None and whitespace-only strings as missing."""

    return value is None or (
        isinstance(value, str) and not value.strip()
    )


def normalize_for_comparison(field_name, value):
    """
    Normalize values only for comparison.

    The original value is retained in the proposed golden record.
    """

    if is_missing(value):
        return None

    if isinstance(value, datetime):
        return value.isoformat()

    if isinstance(value, date):
        return value.isoformat()

    if field_name == "phone":
        return re.sub(r"\D", "", str(value))

    if field_name == "email":
        return str(value).strip().casefold()

    return str(value).strip().casefold()


def build_golden_record_proposal(
    patient_a,
    patient_b,
    survivor_identity,
):
    """
    Build a proposed golden patient record.

    This function does not modify either input patient.

    Conflicting fields use the explicitly selected survivor's value,
    but remain flagged for human review.
    """

    validate_patient_identity(patient_a, "patient_a")
    validate_patient_identity(patient_b, "patient_b")

    validate_patient_identity(
        survivor_identity,
        "survivor_identity",
    )

    identity_a = get_patient_identity(patient_a)
    identity_b = get_patient_identity(patient_b)
    survivor = get_patient_identity(survivor_identity)

    if identity_a == identity_b:
        raise ValueError("patient_a and patient_b must identify different patients.")

    if survivor not in (identity_a, identity_b):
        raise ValueError("survivor_identity must match patient_a or patient_b.")

    if survivor == identity_a:
        survivor_patient = patient_a
    else:
        survivor_patient = patient_b

    golden_record = {}
    field_provenance = {}

    for field_name in GOLDEN_RECORD_FIELDS:
        value_a = patient_a.get(field_name)
        value_b = patient_b.get(field_name)

        missing_a = is_missing(value_a)
        missing_b = is_missing(value_b)

        normalized_a = normalize_for_comparison(
            field_name,
            value_a,
        )

        normalized_b = normalize_for_comparison(
            field_name,
            value_b,
        )

        if missing_a and missing_b:
            selected_value = None
            selected_source = None
            selection_reason = "BOTH_SOURCES_MISSING"
            comparison_status = "MISSING"
            conflict = False

        elif missing_a:
            selected_value = value_b
            selected_source = identity_b
            selection_reason = "PATIENT_A_VALUE_MISSING"
            comparison_status = "ONLY_PATIENT_B_HAS_VALUE"
            conflict = False

        elif missing_b:
            selected_value = value_a
            selected_source = identity_a
            selection_reason = "PATIENT_B_VALUE_MISSING"
            comparison_status = "ONLY_PATIENT_A_HAS_VALUE"
            conflict = False

        elif normalized_a == normalized_b:
            selected_value = survivor_patient.get(field_name)
            selected_source = survivor
            selection_reason = "BOTH_SOURCES_AGREE"
            conflict = False

            if value_a == value_b:
                comparison_status = "AGREEMENT_EXACT"
            else:
                comparison_status = "AGREEMENT_NORMALIZED"

        else:
            selected_value = survivor_patient.get(field_name)
            selected_source = survivor
            selection_reason = (
                "CONFLICT_SURVIVOR_VALUE_SELECTED_PENDING_REVIEW"
            )
            comparison_status = "CONFLICT"
            conflict = True

        golden_record[field_name] = selected_value

        field_provenance[field_name] = {
            "selected_source": selected_source,
            "selection_reason": selection_reason,
            "comparison_status": comparison_status,
            "conflict": conflict,
        }

    conflict_fields = [
        field_name
        for field_name, provenance in field_provenance.items()
        if provenance["conflict"]
    ]

    return {
        "survivor_identity": survivor,
        "golden_record": golden_record,
        "field_provenance": field_provenance,
        "conflict_fields": conflict_fields,
        "requires_human_review": bool(conflict_fields),
    }