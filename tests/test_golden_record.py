from copy import deepcopy
from datetime import date

import pytest

from backend.remediation.golden_record import (
    build_golden_record_proposal,
)


@pytest.fixture
def patient_a():
    return {
        "source_system_id": 1,
        "source_patient_id": "S1-00001",
        "first_name": "Aarav",
        "middle_name": "Raj",
        "last_name": "Shah",
        "date_of_birth": date(1985, 5, 12),
        "gender": "Male",
        "phone": "9876543210",
        "email": "aarav@example.com",
        "address": "10 Main Road",
        "city": "Mumbai",
        "state": "Maharashtra",
        "postal_code": "400001",
    }


@pytest.fixture
def patient_b():
    return {
        "source_system_id": 2,
        "source_patient_id": "S2-00001",
        "first_name": "Aarav",
        "middle_name": "Raj",
        "last_name": "Shah",
        "date_of_birth": date(1985, 5, 12),
        "gender": "Male",
        "phone": "9876543210",
        "email": "aarav@example.com",
        "address": "10 Main Road",
        "city": "Mumbai",
        "state": "Maharashtra",
        "postal_code": "400001",
    }


def test_builds_golden_record_when_sources_agree(
    patient_a,
    patient_b,
):
    survivor = {
        "source_system_id": 1,
        "source_patient_id": "S1-00001",
    }

    result = build_golden_record_proposal(
        patient_a,
        patient_b,
        survivor,
    )

    assert result["golden_record"]["first_name"] == "Aarav"
    assert result["conflict_fields"] == []
    assert result["requires_human_review"] is False

    assert (
        result["field_provenance"]["first_name"]["comparison_status"]
        == "AGREEMENT_EXACT"
    )


def test_uses_other_source_when_survivor_value_is_missing(
    patient_a,
    patient_b,
):
    patient_a["email"] = None

    survivor = {
        "source_system_id": 1,
        "source_patient_id": "S1-00001",
    }

    result = build_golden_record_proposal(
        patient_a,
        patient_b,
        survivor,
    )

    assert result["golden_record"]["email"] == "aarav@example.com"

    provenance = result["field_provenance"]["email"]

    assert provenance["selected_source"] == {
        "source_system_id": 2,
        "source_patient_id": "S2-00001",
    }

    assert provenance["comparison_status"] == "ONLY_PATIENT_B_HAS_VALUE"


def test_flags_conflict_and_selects_survivor_value(
    patient_a,
    patient_b,
):
    patient_b["date_of_birth"] = date(1986, 5, 12)

    survivor = {
        "source_system_id": 1,
        "source_patient_id": "S1-00001",
    }

    result = build_golden_record_proposal(
        patient_a,
        patient_b,
        survivor,
    )

    assert (
        result["golden_record"]["date_of_birth"]
        == date(1985, 5, 12)
    )

    assert "date_of_birth" in result["conflict_fields"]
    assert result["requires_human_review"] is True

    provenance = result["field_provenance"]["date_of_birth"]

    assert provenance["comparison_status"] == "CONFLICT"
    assert provenance["conflict"] is True


def test_uses_patient_b_when_patient_b_is_survivor(
    patient_a,
    patient_b,
):
    patient_a["first_name"] = "Arav"
    patient_b["first_name"] = "Aarav"

    survivor = {
        "source_system_id": 2,
        "source_patient_id": "S2-00001",
    }

    result = build_golden_record_proposal(
        patient_a,
        patient_b,
        survivor,
    )

    assert result["golden_record"]["first_name"] == "Aarav"

    assert (
        result["field_provenance"]["first_name"]["selected_source"]
        == survivor
    )


def test_normalized_phone_agreement_is_not_a_conflict(
    patient_a,
    patient_b,
):
    patient_a["phone"] = "987-654-3210"
    patient_b["phone"] = "9876543210"

    survivor = {
        "source_system_id": 1,
        "source_patient_id": "S1-00001",
    }

    result = build_golden_record_proposal(
        patient_a,
        patient_b,
        survivor,
    )

    assert result["golden_record"]["phone"] == "987-654-3210"

    provenance = result["field_provenance"]["phone"]

    assert provenance["comparison_status"] == "AGREEMENT_NORMALIZED"
    assert provenance["conflict"] is False


def test_both_missing_values_remain_missing(
    patient_a,
    patient_b,
):
    patient_a["middle_name"] = None
    patient_b["middle_name"] = " "

    survivor = {
        "source_system_id": 1,
        "source_patient_id": "S1-00001",
    }

    result = build_golden_record_proposal(
        patient_a,
        patient_b,
        survivor,
    )

    assert result["golden_record"]["middle_name"] is None

    provenance = result["field_provenance"]["middle_name"]

    assert provenance["comparison_status"] == "MISSING"
    assert provenance["selected_source"] is None


def test_does_not_modify_input_records(patient_a, patient_b):
    original_a = deepcopy(patient_a)
    original_b = deepcopy(patient_b)

    survivor = {
        "source_system_id": 1,
        "source_patient_id": "S1-00001",
    }

    build_golden_record_proposal(
        patient_a,
        patient_b,
        survivor,
    )

    assert patient_a == original_a
    assert patient_b == original_b


def test_rejects_survivor_not_in_patient_pair(
    patient_a,
    patient_b,
):
    invalid_survivor = {
        "source_system_id": 3,
        "source_patient_id": "S3-00001",
    }

    with pytest.raises(ValueError, match="must match"):
        build_golden_record_proposal(
            patient_a,
            patient_b,
            invalid_survivor,
        )


def test_rejects_identical_patient_identities(patient_a):
    patient_b = deepcopy(patient_a)

    survivor = {
        "source_system_id": 1,
        "source_patient_id": "S1-00001",
    }

    with pytest.raises(ValueError, match="different patients"):
        build_golden_record_proposal(
            patient_a,
            patient_b,
            survivor,
        )