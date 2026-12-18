import pytest
from contextlib import nullcontext

import backend.workflows.duplicate_review_workflow as workflow


def _identity(source_system_id, source_patient_id):
    return {
        "source_system_id": source_system_id,
        "source_patient_id": source_patient_id,
    }


def _candidate(patient_a, patient_b, blocking_rules=None):
    return {
        "patient_a": patient_a,
        "patient_b": patient_b,
        "match_score": 0.95,
        "classification": "STRONG",
        "evidence_coverage": 1.0,
        "feature_scores": {
            "name": 1.0,
            "date_of_birth": 1.0,
            "phone": 1.0,
            "email": 0.8,
            "gender": 1.0,
        },
        "blocking_rules": blocking_rules or [],
    }


def _resolution(identity, canonical_identity=None, status="UNMAPPED"):
    return {
        "status": status,
        "canonical_identity": canonical_identity or identity,
        "relationship_type": None,
        "cross_reference_id": None,
        "proposal_id": None,
    }


def _configure_workflow_mocks(
    monkeypatch,
    original_candidate,
    canonical_candidate,
    canonical_records,
    resolutions,
):
    """
    Configure deterministic dependencies for workflow tests.

    The first matching call generates the original candidate.
    The second matching call recalculates evidence for the canonical pair.
    """

    monkeypatch.setattr(
        workflow,
        "identity_mapping_lock",
        lambda shared=True: nullcontext(),
    )

    calls = {
        "matching": [],
        "fetch": [],
        "create_review_case": [],
        "build_report": [],
    }

    def fake_find_match_candidates(records, use_blocking=True):
        calls["matching"].append({
            "records": records,
            "use_blocking": use_blocking,
        })

        if use_blocking:
            return [original_candidate]

        if canonical_candidate is None:
            return []

        return [canonical_candidate]

    def fake_resolve_identity(identity):
        key = (
            identity["source_system_id"],
            identity["source_patient_id"],
        )

        if key not in resolutions:
            raise AssertionError(
                f"Unexpected identity resolution request: {key}"
            )

        return resolutions[key]

    def fake_fetch_patient_records(candidate):
        calls["fetch"].append(candidate)

        key_a = (
            candidate["patient_a"]["source_system_id"],
            candidate["patient_a"]["source_patient_id"],
        )
        key_b = (
            candidate["patient_b"]["source_system_id"],
            candidate["patient_b"]["source_patient_id"],
        )

        if key_a not in canonical_records or key_b not in canonical_records:
            raise AssertionError(
                f"Unexpected patient pair requested: {key_a}, {key_b}"
            )

        return (
            canonical_records[key_a],
            canonical_records[key_b],
        )

    def fake_build_investigation_report(
        candidate,
        patient_a,
        patient_b,
    ):
        report = {
            "patient_a": candidate["patient_a"],
            "patient_b": candidate["patient_b"],
            "test_fixture": True,
        }

        calls["build_report"].append({
            "candidate": candidate,
            "patient_a": patient_a,
            "patient_b": patient_b,
        })

        return report

    def fake_create_review_case(
        investigation_report,
        reviewer_reference=None,
    ):
        calls["create_review_case"].append({
            "investigation_report": investigation_report,
            "reviewer_reference": reviewer_reference,
        })

        return {
            "created": True,
            "review_case": {
                "review_case_id": 98765,
                "review_status": "PENDING_REVIEW",
            },
        }

    def fake_get_review_case(review_case_id):
        assert review_case_id == 98765

        return {
            "review_case_id": 98765,
            "review_status": "PENDING_REVIEW",
        }

    monkeypatch.setattr(
        workflow,
        "find_match_candidates",
        fake_find_match_candidates,
    )
    monkeypatch.setattr(
        workflow,
        "resolve_canonical_patient_identity",
        fake_resolve_identity,
    )
    monkeypatch.setattr(
        workflow,
        "fetch_candidate_patient_records",
        fake_fetch_patient_records,
    )
    monkeypatch.setattr(
        workflow,
        "build_investigation_report",
        fake_build_investigation_report,
    )
    monkeypatch.setattr(
        workflow,
        "create_review_case",
        fake_create_review_case,
    )
    monkeypatch.setattr(
        workflow,
        "get_review_case",
        fake_get_review_case,
    )

    return calls


def test_suppresses_pair_already_resolved_to_same_golden_patient(
    monkeypatch,
):
    identity_a = _identity(1, "S1-A")
    identity_b = _identity(3, "S3-B")
    golden_identity = _identity(1, "S1-GOLDEN")

    original_candidate = _candidate(identity_a, identity_b)

    resolutions = {
        (1, "S1-A"): _resolution(
            identity_a,
            golden_identity,
            status="ALIAS",
        ),
        (3, "S3-B"): _resolution(
            identity_b,
            golden_identity,
            status="ALIAS",
        ),
    }

    calls = _configure_workflow_mocks(
        monkeypatch=monkeypatch,
        original_candidate=original_candidate,
        canonical_candidate=None,
        canonical_records={},
        resolutions=resolutions,
    )

    result = workflow.run_duplicate_review_workflow(
        records=[{"test": "record"}],
    )

    assert result["success"] is True
    assert result["suppressed"] is True
    assert result["selected_candidate"] is None
    assert result["case_created"] is False
    assert result["review_case"] is None
    assert result["patient_records_modified"] is False

    assert "same canonical patient" in result["suppression_reason"]

    # No patient fetch or review case creation is needed.
    assert calls["fetch"] == []
    assert calls["create_review_case"] == []
    assert calls["build_report"] == []


def test_resolves_alias_before_recalculating_candidate(
    monkeypatch,
):
    identity_a = _identity(1, "S1-A")
    identity_b = _identity(2, "S2-B")
    identity_c = _identity(3, "S3-C")

    # The original candidate contains B and C.
    original_candidate = _candidate(
        identity_b,
        identity_c,
        blocking_rules=["shared_phone"],
    )

    # B is already an alias of A.
    resolutions = {
        (2, "S2-B"): _resolution(
            identity_b,
            identity_a,
            status="ALIAS",
        ),
        (3, "S3-C"): _resolution(
            identity_c,
            status="UNMAPPED",
        ),
    }

    patient_a = {
        **identity_a,
        "first_name": "Test",
        "last_name": "Patient",
    }
    patient_c = {
        **identity_c,
        "first_name": "Test",
        "last_name": "Patient",
    }

    canonical_records = {
        (1, "S1-A"): patient_a,
        (3, "S3-C"): patient_c,
    }

    # The recalculated candidate must contain A and C, not B and C.
    canonical_candidate = _candidate(
        identity_a,
        identity_c,
    )

    calls = _configure_workflow_mocks(
        monkeypatch=monkeypatch,
        original_candidate=original_candidate,
        canonical_candidate=canonical_candidate,
        canonical_records=canonical_records,
        resolutions=resolutions,
    )

    result = workflow.run_duplicate_review_workflow(
        records=[{"test": "record"}],
        reviewer_reference="pytest-reviewer",
    )

    assert result["success"] is True
    assert result["suppressed"] is False

    selected = result["selected_candidate"]

    assert selected["patient_a"] == identity_a
    assert selected["patient_b"] == identity_c

    # Original blocking evidence must not be transferred to A-C.
    assert selected["blocking_rules"] == []

    assert len(calls["matching"]) == 2
    assert calls["matching"][0]["use_blocking"] is True
    assert calls["matching"][1]["use_blocking"] is False

    # Only one database fetch is needed.
    # The same records are reused for investigation.
    assert len(calls["fetch"]) == 1

    for fetched_candidate in calls["fetch"]:
        assert fetched_candidate["patient_a"] == identity_a
        assert fetched_candidate["patient_b"] == identity_c

    assert len(calls["build_report"]) == 1
    assert calls["build_report"][0]["patient_a"] == patient_a
    assert calls["build_report"][0]["patient_b"] == patient_c

    assert len(calls["create_review_case"]) == 1
    assert (
        calls["create_review_case"][0]["reviewer_reference"]
        == "pytest-reviewer"
    )

    assert result["review_case"]["review_case_id"] == 98765
    assert result["review_status"] == "PENDING_REVIEW"
    assert result["patient_records_modified"] is False


def test_unmapped_pair_preserves_original_blocking_rules(
    monkeypatch,
):
    identity_a = _identity(1, "S1-A")
    identity_b = _identity(2, "S2-B")

    original_blocking_rules = [
        "shared_phone",
        "first_last_name",
    ]

    original_candidate = _candidate(
        identity_a,
        identity_b,
        blocking_rules=original_blocking_rules,
    )

    resolutions = {
        (1, "S1-A"): _resolution(identity_a),
        (2, "S2-B"): _resolution(identity_b),
    }

    patient_a = {**identity_a, "first_name": "Test"}
    patient_b = {**identity_b, "first_name": "Test"}

    canonical_records = {
        (1, "S1-A"): patient_a,
        (2, "S2-B"): patient_b,
    }

    # Matching recalculation produces fresh evidence for the same pair.
    recalculated_candidate = _candidate(
        identity_a,
        identity_b,
        blocking_rules=[],
    )

    calls = _configure_workflow_mocks(
        monkeypatch=monkeypatch,
        original_candidate=original_candidate,
        canonical_candidate=recalculated_candidate,
        canonical_records=canonical_records,
        resolutions=resolutions,
    )

    result = workflow.run_duplicate_review_workflow(
        records=[{"test": "record"}],
    )

    assert result["success"] is True
    assert result["suppressed"] is False

    selected = result["selected_candidate"]

    assert selected["patient_a"] == identity_a
    assert selected["patient_b"] == identity_b
    assert selected["blocking_rules"] == original_blocking_rules

    assert len(calls["create_review_case"]) == 1
    assert result["case_created"] is True
    assert result["patient_records_modified"] is False
    assert len(calls["fetch"]) == 1


def test_suppresses_canonical_pair_that_fails_matching_thresholds(
    monkeypatch,
):
    identity_a = _identity(1, "S1-A")
    identity_b = _identity(2, "S2-B")

    original_candidate = _candidate(identity_a, identity_b)

    resolutions = {
        (1, "S1-A"): _resolution(identity_a),
        (2, "S2-B"): _resolution(identity_b),
    }

    patient_a = {**identity_a, "first_name": "Test A"}
    patient_b = {**identity_b, "first_name": "Unrelated"}

    canonical_records = {
        (1, "S1-A"): patient_a,
        (2, "S2-B"): patient_b,
    }

    calls = _configure_workflow_mocks(
        monkeypatch=monkeypatch,
        original_candidate=original_candidate,
        canonical_candidate=None,
        canonical_records=canonical_records,
        resolutions=resolutions,
    )

    result = workflow.run_duplicate_review_workflow(
        records=[{"test": "record"}],
    )

    assert result["success"] is True
    assert result["suppressed"] is True
    assert result["selected_candidate"] is None
    assert result["case_created"] is False
    assert result["review_case"] is None
    assert result["patient_records_modified"] is False

    assert "did not meet" in result["suppression_reason"]

    # The pair was fetched and recalculated, but not sent for review.
    assert len(calls["fetch"]) == 1
    assert len(calls["matching"]) == 2
    assert calls["matching"][1]["use_blocking"] is False

    assert calls["create_review_case"] == []
    assert calls["build_report"] == []