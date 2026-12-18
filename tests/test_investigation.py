from datetime import date

import pytest

from backend.investigation.investigation_service import (
    build_investigation_report,
)


@pytest.fixture
def patient_a():
    return {
        "source_system_id": 1,
        "source_patient_id": "S1-00001",
        "first_name": "Rahul",
        "middle_name": None,
        "last_name": "Sharma",
        "full_name": "Rahul Sharma",
        "date_of_birth": date(1990, 5, 15),
        "phone": "9876543210",
        "email": "rahul@example.com",
        "gender": "Male",
    }


@pytest.fixture
def patient_b():
    return {
        "source_system_id": 2,
        "source_patient_id": "S2-00351",
        "first_name": "Rahul",
        "middle_name": None,
        "last_name": "Sharma",
        "full_name": "Rahul Sharma",
        "date_of_birth": date(1990, 5, 15),
        "phone": "9876543210",
        "email": "rahul@example.com",
        "gender": "Male",
    }


@pytest.fixture
def candidate():
    return {
        "patient_a": {
            "source_system_id": 1,
            "source_patient_id": "S1-00001",
        },
        "patient_b": {
            "source_system_id": 2,
            "source_patient_id": "S2-00351",
        },
        "match_score": 1.0,
        "classification": "STRONG",
        "evidence_coverage": 1.0,
        "feature_scores": {
            "name": 1.0,
            "date_of_birth": 1.0,
            "phone": 1.0,
            "email": 1.0,
            "gender": 1.0,
        },
        "blocking_rules": ["phone", "email"],
    }


def test_builds_report_for_strong_candidate(
    candidate,
    patient_a,
    patient_b,
):
    report = build_investigation_report(
        candidate,
        patient_a,
        patient_b,
    )

    assert report["classification"] == "STRONG"
    assert report["match_score"] == 1.0
    assert report["evidence_coverage"] == 1.0

    assert report["conflicting_features"] == []
    assert report["missing_features"] == []

    assert report["review_status"] == "PENDING_REVIEW"
    assert report["requires_human_approval"] is True


def test_identifies_exact_agreement(
    candidate,
    patient_a,
    patient_b,
):
    report = build_investigation_report(
        candidate,
        patient_a,
        patient_b,
    )

    for feature in report["feature_evidence"].values():
        assert feature["status"] == "EXACT_AGREEMENT"


def test_identifies_partial_agreement(
    candidate,
    patient_a,
    patient_b,
):
    candidate["feature_scores"]["date_of_birth"] = 0.65

    report = build_investigation_report(
        candidate,
        patient_a,
        patient_b,
    )

    assert (
        report["feature_evidence"]["date_of_birth"]["status"]
        == "PARTIAL_AGREEMENT"
    )

    assert "date_of_birth" not in report["conflicting_features"]


def test_identifies_conflicting_attributes(
    candidate,
    patient_a,
    patient_b,
):
    candidate["feature_scores"]["phone"] = 0.0
    patient_b["phone"] = "9123456780"

    report = build_investigation_report(
        candidate,
        patient_a,
        patient_b,
    )

    assert "phone" in report["conflicting_features"]

    assert (
        report["feature_evidence"]["phone"]["status"]
        == "CONFLICT"
    )

    assert "conflicting" in report["recommendation"].lower()


def test_identifies_missing_evidence(
    candidate,
    patient_a,
    patient_b,
):
    candidate["feature_scores"]["email"] = None
    patient_a["email"] = None
    patient_b["email"] = None

    report = build_investigation_report(
        candidate,
        patient_a,
        patient_b,
    )

    assert "email" in report["missing_features"]

    assert (
        report["feature_evidence"]["email"]["status"]
        == "UNAVAILABLE"
    )


def test_generates_recommendation_for_possible_match(
    candidate,
    patient_a,
    patient_b,
):
    candidate["classification"] = "POSSIBLE"
    candidate["match_score"] = 0.75

    report = build_investigation_report(
        candidate,
        patient_a,
        patient_b,
    )

    assert report["classification"] == "POSSIBLE"
    assert "manually" in report["recommendation"].lower()


def test_rejects_mismatched_patient_identity(
    candidate,
    patient_a,
    patient_b,
):
    patient_b["source_patient_id"] = "S2-99999"

    with pytest.raises(
        ValueError,
        match="do not match the candidate pair",
    ):
        build_investigation_report(
            candidate,
            patient_a,
            patient_b,
        )


def test_rejects_missing_patient_identity(
    candidate,
    patient_a,
    patient_b,
):
    patient_a.pop("source_patient_id")

    with pytest.raises(
        ValueError,
        match="source_system_id",
    ):
        build_investigation_report(
            candidate,
            patient_a,
            patient_b,
        )


def test_rejects_invalid_feature_score(
    candidate,
    patient_a,
    patient_b,
):
    candidate["feature_scores"]["phone"] = 1.5

    with pytest.raises(
        ValueError,
        match="Invalid feature score",
    ):
        build_investigation_report(
            candidate,
            patient_a,
            patient_b,
        )


def test_rejects_missing_feature_score(
    candidate,
    patient_a,
    patient_b,
):
    candidate["feature_scores"].pop("email")

    with pytest.raises(
        ValueError,
        match="missing the 'email' feature score",
    ):
        build_investigation_report(
            candidate,
            patient_a,
            patient_b,
        )


def test_report_requires_human_approval(
    candidate,
    patient_a,
    patient_b,
):
    report = build_investigation_report(
        candidate,
        patient_a,
        patient_b,
    )

    assert report["requires_human_approval"] is True
    assert report["review_status"] == "PENDING_REVIEW"


def test_does_not_modify_patient_records(
    candidate,
    patient_a,
    patient_b,
):
    original_a = patient_a.copy()
    original_b = patient_b.copy()

    build_investigation_report(
        candidate,
        patient_a,
        patient_b,
    )

    assert patient_a == original_a
    assert patient_b == original_b