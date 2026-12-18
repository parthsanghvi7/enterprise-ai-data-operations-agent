from datetime import date

from backend.data_quality.matching import (
    compare_names,
    compare_dates,
    compare_exact_values,
    calculate_match_score,
    classify_match,
    find_match_candidates,
)
from backend.data_quality.normalization import normalize_patient_record


def test_compare_names():
    score = compare_names("john smith", "john m smith")

    assert score is not None
    assert 0 < score < 1


def test_compare_dates():
    assert compare_dates(
        date(1990, 5, 20),
        date(1990, 5, 20),
    ) == 1.0

    assert compare_dates(
        date(1990, 5, 20),
        date(1991, 5, 20),
    ) == 0.65

    assert compare_dates(
        date(1990, 5, 20),
        date(1995, 5, 20),
    ) == 0.0


def test_compare_exact_values():
    assert compare_exact_values("9876543210", "9876543210") == 1.0
    assert compare_exact_values("9876543210", "1234567890") == 0.0
    assert compare_exact_values(None, "9876543210") is None


def test_calculate_match_score():
    patient_a = {
        "full_name": "john smith",
        "date_of_birth": date(1990, 5, 20),
        "phone": "9876543210",
        "email": "john@example.com",
        "gender": "male",
    }

    patient_b = {
        "full_name": "john m smith",
        "date_of_birth": date(1990, 5, 20),
        "phone": "9876543210",
        "email": "john@example.com",
        "gender": "male",
    }

    result = calculate_match_score(patient_a, patient_b)

    assert result["match_score"] > 0.80
    assert result["evidence_coverage"] == 1.0



def test_missing_values_do_not_reduce_match_score():
    patient_a = {
        "full_name": "john smith",
        "date_of_birth": date(1990, 5, 20),
        "phone": None,
        "email": None,
        "gender": "male",
    }

    patient_b = {
        "full_name": "john smith",
        "date_of_birth": date(1990, 5, 20),
        "phone": None,
        "email": None,
        "gender": "male",
    }

    result = calculate_match_score(patient_a, patient_b)

    assert result["match_score"] == 1.0
    assert result["evidence_coverage"] == 0.55
    assert result["feature_scores"]["phone"] is None
    assert result["feature_scores"]["email"] is None




def test_classify_match():
    assert classify_match(0.59) == "BELOW_THRESHOLD"
    assert classify_match(0.60) == "WEAK"
    assert classify_match(0.65) == "WEAK"
    assert classify_match(0.6999) == "WEAK"

    assert classify_match(0.70) == "POSSIBLE"
    assert classify_match(0.75) == "POSSIBLE"
    assert classify_match(0.7999) == "POSSIBLE"

    assert classify_match(0.80) == "STRONG"
    assert classify_match(0.90) == "STRONG"
    assert classify_match(1.00) == "STRONG"




def test_find_match_candidates_only_compares_different_sources():
    records = [
        {
            "source_system_id": 1,
            "source_patient_id": "S1-00001",
            "first_name": "John",
            "middle_name": None,
            "last_name": "Smith",
            "date_of_birth": "1990-05-20",
            "gender": "Male",
            "phone": "9876543210",
            "email": "john@example.com",
        },
        {
            "source_system_id": 2,
            "source_patient_id": "S2-00001",
            "first_name": "John",
            "middle_name": "M",
            "last_name": "Smith",
            "date_of_birth": "1990-05-20",
            "gender": "Male",
            "phone": "9876543210",
            "email": "john@example.com",
        },
        {
            "source_system_id": 1,
            "source_patient_id": "S1-00002",
            "first_name": "John",
            "middle_name": None,
            "last_name": "Smith",
            "date_of_birth": "1990-05-20",
            "gender": "Male",
            "phone": "9876543210",
            "email": "john@example.com",
        },
    ]

    candidates = find_match_candidates(records)

    # Two cross-source comparisons should be returned.
    assert len(candidates) == 2

    # Verify that every candidate comes from different source systems.
    for candidate in candidates:
        assert (
            candidate["patient_a"]["source_system_id"]
            != candidate["patient_b"]["source_system_id"]
        )

    # Verify that both Apollo records were compared with the Fortis record.
    candidate_pairs = {
        (
            candidate["patient_a"]["source_patient_id"],
            candidate["patient_b"]["source_patient_id"],
        )
        for candidate in candidates
    }

    assert candidate_pairs == {
        ("S1-00001", "S2-00001"),
        ("S1-00002", "S2-00001"),
    }



def test_invalid_minimum_score():
    try:
        find_match_candidates([], minimum_score=1.5)
    except ValueError as error:
        assert str(error) == "minimum_score must be between 0 and 1."
    else:
        raise AssertionError("Expected ValueError")



def test_conflicting_valid_values_reduce_match_score():
    patient_a = {
        "full_name": "john smith",
        "date_of_birth": date(1990, 5, 20),
        "phone": "9876543210",
        "email": "john@example.com",
        "gender": "male",
    }

    patient_b = {
        "full_name": "john smith",
        "date_of_birth": date(1990, 5, 20),
        "phone": "9123456780",
        "email": "different@example.com",
        "gender": "male",
    }

    result = calculate_match_score(patient_a, patient_b)

    assert result["match_score"] == 0.55
    assert result["evidence_coverage"] == 1.0
    assert result["feature_scores"]["phone"] == 0.0
    assert result["feature_scores"]["email"] == 0.0



def test_invalid_values_do_not_reduce_match_score():
    raw_patient_a = {
        "source_system_id": 1,
        "source_patient_id": "A001",
        "first_name": "John",
        "middle_name": None,
        "last_name": "Smith",
        "date_of_birth": "1990-05-20",
        "phone": "12345",
        "email": "invalid-email",
        "gender": "male",
    }

    raw_patient_b = {
        "source_system_id": 2,
        "source_patient_id": "B001",
        "first_name": "John",
        "middle_name": None,
        "last_name": "Smith",
        "date_of_birth": "1990-05-20",
        "phone": "9876543210",
        "email": "john@example.com",
        "gender": "male",
    }

    patient_a = normalize_patient_record(raw_patient_a)
    patient_b = normalize_patient_record(raw_patient_b)

    result = calculate_match_score(patient_a, patient_b)

    assert patient_a["phone"] is None
    assert patient_a["email"] is None

    assert result["match_score"] == 1.0
    assert result["evidence_coverage"] == 0.55
    assert result["feature_scores"]["phone"] is None
    assert result["feature_scores"]["email"] is None
