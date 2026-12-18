import json
from pathlib import Path

from backend.data_quality.matching import (
    find_match_candidates,
    generate_blocked_pairs,
    get_blocking_statistics,
)


DATA_DIR = Path("data/synthetic")


def load_patient_records():
    with (DATA_DIR / "patient_records.json").open(
        encoding="utf-8"
    ) as file:
        return json.load(file)


def load_ground_truth():
    with (DATA_DIR / "ground_truth.json").open(
        encoding="utf-8"
    ) as file:
        return json.load(file)


def canonical_pair(record_a, record_b):
    key_a = (
        record_a["source_system_id"],
        record_a["source_patient_id"],
    )
    key_b = (
        record_b["source_system_id"],
        record_b["source_patient_id"],
    )

    return frozenset((key_a, key_b))


def test_blocking_finds_all_ground_truth_pairs():
    records = load_patient_records()
    ground_truth = load_ground_truth()

    blocked_pairs = generate_blocked_pairs(records)

    blocked_pair_keys = {
        canonical_pair(
            pair["patient_a"],
            pair["patient_b"],
        )
        for pair in blocked_pairs
    }

    ground_truth_keys = {
        frozenset((
            (
                pair["original_source_id"],
                pair["original_patient_id"],
            ),
            (
                pair["duplicate_source_id"],
                pair["duplicate_patient_id"],
            ),
        ))
        for pair in ground_truth
    }

    assert len(ground_truth_keys) == 50
    assert ground_truth_keys.issubset(blocked_pair_keys)


def test_blocking_only_generates_cross_source_pairs():
    records = load_patient_records()

    blocked_pairs = generate_blocked_pairs(records)

    for pair in blocked_pairs:
        assert (
            pair["patient_a"]["source_system_id"]
            != pair["patient_b"]["source_system_id"]
        )


def test_blocking_pairs_are_unique():
    records = load_patient_records()

    blocked_pairs = generate_blocked_pairs(records)

    pair_keys = [
        canonical_pair(
            pair["patient_a"],
            pair["patient_b"],
        )
        for pair in blocked_pairs
    ]

    assert len(pair_keys) == len(set(pair_keys))


def test_blocking_statistics_are_consistent():
    records = load_patient_records()

    statistics = get_blocking_statistics(records)

    assert statistics["total_possible_pairs"] > 0

    assert (
        statistics["blocked_pairs"]
        + statistics["comparisons_avoided"]
        == statistics["total_possible_pairs"]
    )

    assert 0 <= statistics["reduction_percentage"] <= 100


def test_blocking_preserves_matching_results():
    records = load_patient_records()

    blocked_candidates = find_match_candidates(
        records,
        use_blocking=True,
    )

    exhaustive_candidates = find_match_candidates(
        records,
        use_blocking=False,
    )

    blocked_keys = {
        canonical_pair(
            candidate["patient_a"],
            candidate["patient_b"],
        )
        for candidate in blocked_candidates
    }

    exhaustive_keys = {
        canonical_pair(
            candidate["patient_a"],
            candidate["patient_b"],
        )
        for candidate in exhaustive_candidates
    }

    assert blocked_keys == exhaustive_keys