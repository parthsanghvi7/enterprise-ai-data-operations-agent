import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median
from time import perf_counter

from backend.data_quality.matching import (
    MATCH_WEIGHTS,
    find_match_candidates,
    generate_blocked_pairs,
    get_blocking_statistics,
)


DATA_DIR = Path("data/synthetic")


def create_pair_key(patient_a: dict, patient_b: dict) -> tuple:
    record_a = (
        patient_a["source_system_id"],
        patient_a["source_patient_id"],
    )
    record_b = (
        patient_b["source_system_id"],
        patient_b["source_patient_id"],
    )
    return tuple(sorted([record_a, record_b]))


def calculate_metrics(actual_pairs: set, predicted_pairs: set) -> dict:
    true_positives = len(actual_pairs & predicted_pairs)
    false_positives = len(predicted_pairs - actual_pairs)
    false_negatives = len(actual_pairs - predicted_pairs)

    precision = (
        true_positives / (true_positives + false_positives)
        if true_positives + false_positives > 0
        else 0.0
    )

    recall = (
        true_positives / (true_positives + false_negatives)
        if true_positives + false_negatives > 0
        else 0.0
    )

    f1_score = (
        2 * precision * recall / (precision + recall)
        if precision + recall > 0
        else 0.0
    )

    return {
        "true_positives": true_positives,
        "false_positives": false_positives,
        "false_negatives": false_negatives,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1_score": round(f1_score, 4),
    }


def format_patient_id(patient: dict) -> str:
    return (
        f"Source {patient['source_system_id']} "
        f"({patient['source_patient_id']})"
    )


def format_original_patient(record: dict) -> None:
    full_name = " ".join(
        value
        for value in [
            record.get("first_name"),
            record.get("middle_name"),
            record.get("last_name"),
        ]
        if value
    )

    print(f"  Name:       {full_name or 'Missing'}")
    print(f"  DOB:        {record.get('date_of_birth')}")
    print(f"  Gender:     {record.get('gender')}")
    print(f"  Phone:      {record.get('phone')}")
    print(f"  Email:      {record.get('email')}")


def print_candidate_details(
    candidate: dict,
    record_lookup: dict,
) -> None:
    patient_a = candidate["patient_a"]
    patient_b = candidate["patient_b"]

    print(
        f"{format_patient_id(patient_a)} <--> "
        f"{format_patient_id(patient_b)}"
    )

    print(f"  Match score:       {candidate['match_score']}")
    print(f"  Classification:    {candidate['classification']}")
    print(f"  Evidence coverage: {candidate['evidence_coverage']}")

    print("\n  Blocking rules:")
    for rule in candidate.get("blocking_rules", []):
        print(f"    {rule}")

    print("\n  Patient A original data:")
    record_a = record_lookup[
        (patient_a["source_system_id"], patient_a["source_patient_id"])
    ]
    format_original_patient(record_a)

    print("\n  Patient B original data:")
    record_b = record_lookup[
        (patient_b["source_system_id"], patient_b["source_patient_id"])
    ]
    format_original_patient(record_b)

    print("\n  Feature scores:")
    for feature, score in candidate["feature_scores"].items():
        print(f"    {feature}: {score}")


def load_json_file(filename: str):
    file_path = DATA_DIR / filename

    if not file_path.exists():
        raise FileNotFoundError(
            f"Required evaluation file not found: {file_path}"
        )

    with file_path.open("r", encoding="utf-8") as file:
        return json.load(file)


def create_positive_ground_truth_pairs(ground_truth: list) -> set:
    return {
        create_pair_key(
            {
                "source_system_id": pair["original_source_id"],
                "source_patient_id": pair["original_patient_id"],
            },
            {
                "source_system_id": pair["duplicate_source_id"],
                "source_patient_id": pair["duplicate_patient_id"],
            },
        )
        for pair in ground_truth
    }


def create_negative_ground_truth_pairs(
    hard_negative_ground_truth: list,
) -> set:
    negative_pairs = set()

    for pair in hard_negative_ground_truth:
        if pair.get("is_duplicate") is not False:
            raise ValueError(
                f"Hard-negative pair {pair.get('pair_id')} "
                "must have is_duplicate set to false."
            )

        pair_key = create_pair_key(
            pair["patient_a"],
            pair["patient_b"],
        )

        if pair_key in negative_pairs:
            raise ValueError(
                f"Duplicate hard-negative pair found: {pair_key}"
            )

        negative_pairs.add(pair_key)

    return negative_pairs


def analyze_positive_evidence(
    actual_pairs: set,
    candidate_lookup: dict,
) -> dict:
    """
    Analyze feature availability and evidence coverage for accepted
    genuine duplicate pairs.

    A feature is available when its feature score is not None.
    Coverage is the sum of weights for available features.
    """

    genuine_candidates = [
        (pair_key, candidate)
        for pair_key, candidate in candidate_lookup.items()
        if pair_key in actual_pairs
    ]

    coverage_values = []
    coverage_distribution = Counter()
    feature_availability = Counter()
    feature_score_distribution = defaultdict(list)
    partial_evidence_pairs = []

    for pair_key, candidate in genuine_candidates:
        feature_scores = candidate["feature_scores"]

        available_features = [
            feature
            for feature, score in feature_scores.items()
            if score is not None
        ]

        missing_features = [
            feature
            for feature, score in feature_scores.items()
            if score is None
        ]

        coverage = candidate["evidence_coverage"]
        coverage_values.append(coverage)

        coverage_distribution[f"{coverage:.2f}"] += 1

        for feature in available_features:
            feature_availability[feature] += 1
            feature_score_distribution[feature].append(
                feature_scores[feature]
            )

        if missing_features:
            partial_evidence_pairs.append({
                "pair_key": pair_key,
                "match_score": candidate["match_score"],
                "classification": candidate["classification"],
                "evidence_coverage": coverage,
                "available_features": available_features,
                "missing_features": missing_features,
                "feature_scores": feature_scores,
            })

    total_genuine_pairs = len(actual_pairs)
    accepted_genuine_pairs = len(genuine_candidates)

    return {
        "total_genuine_pairs": total_genuine_pairs,
        "accepted_genuine_pairs": accepted_genuine_pairs,
        "not_accepted_genuine_pairs": (
            total_genuine_pairs - accepted_genuine_pairs
        ),
        "coverage_values": coverage_values,
        "minimum_coverage": (
            min(coverage_values) if coverage_values else None
        ),
        "maximum_coverage": (
            max(coverage_values) if coverage_values else None
        ),
        "average_coverage": (
            round(mean(coverage_values), 4)
            if coverage_values else None
        ),
        "median_coverage": (
            round(median(coverage_values), 4)
            if coverage_values else None
        ),
        "coverage_distribution": dict(
            sorted(coverage_distribution.items())
        ),
        "feature_availability": dict(feature_availability),
        "feature_score_averages": {
            feature: round(mean(scores), 4)
            for feature, scores in feature_score_distribution.items()
            if scores
        },
        "partial_evidence_pairs": partial_evidence_pairs,
    }


def evaluate_hard_negatives(
    hard_negative_ground_truth: list,
    blocked_pair_keys: set,
    candidate_lookup: dict,
    exhaustive_candidate_lookup: dict,
) -> dict:
    """
    Evaluate labelled non-duplicate pairs against the matching pipeline.

    Exhaustive results are diagnostic only. A pair is considered
    accepted only when it appears in the blocked candidate results.
    """

    scenario_results = defaultdict(
        lambda: {
            "total_pairs": 0,
            "blocked_pairs": 0,
            "accepted_pairs": 0,
            "rejected_pairs": 0,
            "accepted_by_classification": Counter(),
            "rejection_reasons": Counter(),
        }
    )

    pair_results = []
    accepted_negative_pairs = set()
    rejection_reasons = Counter()
    accepted_classifications = Counter()

    for pair in hard_negative_ground_truth:
        pair_key = create_pair_key(
            pair["patient_a"],
            pair["patient_b"],
        )

        scenario = pair["scenario"]
        blocked = pair_key in blocked_pair_keys
        candidate = candidate_lookup.get(pair_key)
        exhaustive_candidate = exhaustive_candidate_lookup.get(pair_key)

        if candidate:
            status = f"ACCEPTED_{candidate['classification']}"
            reason = "ACCEPTED_BY_MATCHING_PIPELINE"
            accepted_negative_pairs.add(pair_key)
            accepted_classifications[candidate["classification"]] += 1

        elif not blocked and exhaustive_candidate:
            status = "REJECTED_BY_BLOCKING"
            reason = "BLOCKING_MISS"

        elif blocked:
            status = "REJECTED_BY_MATCHING"
            reason = "BLOCKED_BUT_REJECTED_BY_MATCH_FILTERS"

        else:
            status = "REJECTED"
            reason = "NOT_ACCEPTED_BY_EXHAUSTIVE_MATCHING"

        rejection_reasons[reason] += 1

        scenario_result = scenario_results[scenario]
        scenario_result["total_pairs"] += 1

        if blocked:
            scenario_result["blocked_pairs"] += 1

        if candidate:
            scenario_result["accepted_pairs"] += 1
            scenario_result["accepted_by_classification"][
                candidate["classification"]
            ] += 1
        else:
            scenario_result["rejected_pairs"] += 1
            scenario_result["rejection_reasons"][reason] += 1

        diagnostic_candidate = candidate or exhaustive_candidate

        pair_results.append({
            "pair_id": pair.get("pair_id"),
            "scenario": scenario,
            "pair_key": pair_key,
            "status": status,
            "reason": reason,
            "was_blocked": blocked,
            "match_score": (
                diagnostic_candidate["match_score"]
                if diagnostic_candidate else None
            ),
            "classification": (
                diagnostic_candidate["classification"]
                if diagnostic_candidate else None
            ),
            "evidence_coverage": (
                diagnostic_candidate["evidence_coverage"]
                if diagnostic_candidate else None
            ),
            "candidate": candidate,
        })

    total_negative_pairs = len(hard_negative_ground_truth)
    accepted_count = len(accepted_negative_pairs)
    rejected_count = total_negative_pairs - accepted_count

    scenario_summary = {}

    for scenario, values in sorted(scenario_results.items()):
        total = values["total_pairs"]
        accepted = values["accepted_pairs"]

        scenario_summary[scenario] = {
            "total_pairs": total,
            "blocked_pairs": values["blocked_pairs"],
            "accepted_pairs": accepted,
            "rejected_pairs": values["rejected_pairs"],
            "acceptance_rate": (
                round(accepted / total, 4) if total else 0.0
            ),
            "rejection_rate": (
                round(values["rejected_pairs"] / total, 4)
                if total else 0.0
            ),
            "accepted_by_classification": dict(
                values["accepted_by_classification"]
            ),
            "rejection_reasons": dict(values["rejection_reasons"]),
        }

    return {
        "total_hard_negative_pairs": total_negative_pairs,
        "accepted_negative_pairs": accepted_count,
        "rejected_negative_pairs": rejected_count,
        "negative_false_positive_rate": (
            round(accepted_count / total_negative_pairs, 4)
            if total_negative_pairs else 0.0
        ),
        "negative_rejection_rate": (
            round(rejected_count / total_negative_pairs, 4)
            if total_negative_pairs else 0.0
        ),
        "accepted_by_classification": dict(accepted_classifications),
        "rejection_reasons": dict(rejection_reasons),
        "scenario_summary": scenario_summary,
        "pair_results": pair_results,
        "accepted_pair_keys": accepted_negative_pairs,
    }


def run_matching_evaluation() -> dict:
    records = load_json_file("patient_records.json")
    ground_truth = load_json_file("ground_truth.json")
    hard_negative_ground_truth = load_json_file(
        "hard_negative_ground_truth.json"
    )

    record_lookup = {
        (record["source_system_id"], record["source_patient_id"]): record
        for record in records
    }

    actual_pairs = create_positive_ground_truth_pairs(ground_truth)
    known_negative_pairs = create_negative_ground_truth_pairs(
        hard_negative_ground_truth
    )

    overlap = actual_pairs & known_negative_pairs
    if overlap:
        raise ValueError(
            "A pair is labelled as both a duplicate and a hard negative: "
            f"{sorted(overlap)}"
        )

    blocking_start = perf_counter()
    blocked_pairs = generate_blocked_pairs(records)
    blocking_generation_time = perf_counter() - blocking_start

    blocked_pair_keys = {
        create_pair_key(pair["patient_a"], pair["patient_b"])
        for pair in blocked_pairs
    }

    blocking_metrics = calculate_metrics(
        actual_pairs,
        blocked_pair_keys,
    )

    blocking_statistics = get_blocking_statistics(records)

    blocked_matching_start = perf_counter()
    candidates = find_match_candidates(records, use_blocking=True)
    blocked_matching_time = perf_counter() - blocked_matching_start

    exhaustive_start = perf_counter()
    exhaustive_candidates = find_match_candidates(
        records,
        use_blocking=False,
    )
    exhaustive_matching_time = perf_counter() - exhaustive_start

    candidate_lookup = {
        create_pair_key(
            candidate["patient_a"],
            candidate["patient_b"],
        ): candidate
        for candidate in candidates
    }

    exhaustive_candidate_lookup = {
        create_pair_key(
            candidate["patient_a"],
            candidate["patient_b"],
        ): candidate
        for candidate in exhaustive_candidates
    }

    exhaustive_candidate_keys = set(exhaustive_candidate_lookup)
    all_predicted_pairs = set(candidate_lookup)

    weak_predicted_pairs = {
        key for key, candidate in candidate_lookup.items()
        if candidate["classification"] == "WEAK"
    }

    possible_predicted_pairs = {
        key for key, candidate in candidate_lookup.items()
        if candidate["classification"] == "POSSIBLE"
    }

    strong_predicted_pairs = {
        key for key, candidate in candidate_lookup.items()
        if candidate["classification"] == "STRONG"
    }

    possible_or_strong_pairs = (
        possible_predicted_pairs | strong_predicted_pairs
    )

    all_candidate_metrics = calculate_metrics(
        actual_pairs, all_predicted_pairs
    )
    weak_match_metrics = calculate_metrics(
        actual_pairs, weak_predicted_pairs
    )
    possible_match_metrics = calculate_metrics(
        actual_pairs, possible_predicted_pairs
    )
    possible_or_strong_metrics = calculate_metrics(
        actual_pairs, possible_or_strong_pairs
    )
    strong_match_metrics = calculate_metrics(
        actual_pairs, strong_predicted_pairs
    )

    hard_negative_results = evaluate_hard_negatives(
        hard_negative_ground_truth,
        blocked_pair_keys,
        candidate_lookup,
        exhaustive_candidate_lookup,
    )

    evidence_analysis = analyze_positive_evidence(
        actual_pairs,
        candidate_lookup,
    )

    accepted_positive_pairs = actual_pairs & all_predicted_pairs
    positive_recall = (
        len(accepted_positive_pairs) / len(actual_pairs)
        if actual_pairs else 0.0
    )

    labelled_precision_denominator = (
        len(accepted_positive_pairs)
        + hard_negative_results["accepted_negative_pairs"]
    )

    labelled_precision = (
        len(accepted_positive_pairs) / labelled_precision_denominator
        if labelled_precision_denominator else 0.0
    )

    unlabelled_candidate_pairs = (
        all_predicted_pairs - actual_pairs - known_negative_pairs
    )

    missed_strong_pairs = actual_pairs - strong_predicted_pairs
    missed_blocking_pairs = actual_pairs - blocked_pair_keys

    return {
        "total_records": len(records),
        "total_ground_truth_pairs": len(actual_pairs),
        "total_known_hard_negatives": len(known_negative_pairs),
        "blocking_metrics": blocking_metrics,
        "blocking_statistics": blocking_statistics,
        "blocking_generation_time_seconds": round(
            blocking_generation_time, 6
        ),
        "total_candidates": len(all_predicted_pairs),
        "all_candidate_metrics": all_candidate_metrics,
        "weak_match_metrics": weak_match_metrics,
        "possible_match_metrics": possible_match_metrics,
        "possible_or_strong_metrics": possible_or_strong_metrics,
        "strong_match_metrics": strong_match_metrics,
        "blocked_matching_time_seconds": round(
            blocked_matching_time, 6
        ),
        "exhaustive_matching_time_seconds": round(
            exhaustive_matching_time, 6
        ),
        "exhaustive_accepted_candidates": len(exhaustive_candidate_keys),
        "matching_results_preserved": (
            all_predicted_pairs == exhaustive_candidate_keys
        ),
        "positive_recall": round(positive_recall, 4),
        "labelled_precision": round(labelled_precision, 4),
        "hard_negative_results": hard_negative_results,
        "evidence_analysis": evidence_analysis,
        "unlabelled_candidate_pairs": [
            candidate_lookup[key]
            for key in sorted(unlabelled_candidate_pairs)
        ],
        "missed_strong_matches": [
            {
                "pair_key": key,
                "candidate": candidate_lookup.get(key),
            }
            for key in sorted(missed_strong_pairs)
        ],
        "missed_blocking_pairs": sorted(missed_blocking_pairs),
        "record_lookup": record_lookup,
    }



def print_evidence_analysis(evidence: dict) -> None:
    print("\nGENUINE MATCH EVIDENCE COVERAGE")
    print("=" * 60)

    print(f"Total genuine pairs: {evidence['total_genuine_pairs']}")
    print(
        f"Accepted genuine pairs: "
        f"{evidence['accepted_genuine_pairs']}"
    )
    print(
        f"Not accepted: "
        f"{evidence['not_accepted_genuine_pairs']}"
    )

    print("\nConfigured feature weights:")
    for feature, weight in MATCH_WEIGHTS.items():
        print(f"  {feature}: {weight:.2f}")

    print("\nEvidence coverage statistics:")
    print(f"  Minimum: {evidence['minimum_coverage']}")
    print(f"  Maximum: {evidence['maximum_coverage']}")
    print(f"  Average: {evidence['average_coverage']}")
    print(f"  Median:  {evidence['median_coverage']}")

    print("\nCoverage distribution:")
    for coverage, count in evidence["coverage_distribution"].items():
        print(f"  {coverage}: {count} genuine pairs")

    print("\nFeature availability among accepted genuine pairs:")
    total = evidence["accepted_genuine_pairs"]

    for feature, weight in MATCH_WEIGHTS.items():
        count = evidence["feature_availability"].get(feature, 0)
        percentage = count / total * 100 if total else 0.0

        print(
            f"  {feature}: {count}/{total} "
            f"({percentage:.1f}%) | weight: {weight:.2f}"
        )

    print("\nAverage feature agreement among available values:")
    for feature, average_score in evidence[
        "feature_score_averages"
    ].items():
        print(f"  {feature}: {average_score:.4f}")

    # Show only the aggregate incomplete-evidence count.
    partial_pairs = evidence["partial_evidence_pairs"]

    print("\nIncomplete evidence summary:")
    print(f"  Genuine pairs with incomplete evidence: {len(partial_pairs)}")
    print(
        f"  Genuine pairs with complete evidence: "
        f"{total - len(partial_pairs)}"
    )



def print_evaluation_report() -> None:
    results = run_matching_evaluation()

    print("\nPATIENT MATCHING EVALUATION")
    print("=" * 60)

    print(f"Total patient records: {results['total_records']}")
    print(
        f"Ground truth duplicate pairs: "
        f"{results['total_ground_truth_pairs']}"
    )
    print(
        f"Known hard-negative pairs: "
        f"{results['total_known_hard_negatives']}"
    )

    print("\nCANDIDATE BLOCKING EVALUATION")
    print("=" * 60)

    blocking_statistics = results["blocking_statistics"]
    blocking_metrics = results["blocking_metrics"]

    print(
        f"Total possible cross-source pairs: "
        f"{blocking_statistics['total_possible_pairs']}"
    )
    print(
        f"Blocked candidate pairs: "
        f"{blocking_statistics['blocked_pairs']}"
    )
    print(
        f"Comparisons avoided: "
        f"{blocking_statistics['comparisons_avoided']}"
    )
    print(
        f"Comparison reduction: "
        f"{blocking_statistics['reduction_percentage']}%"
    )

    print("\nBlocking metrics against genuine duplicate labels:")
    for metric, value in blocking_metrics.items():
        print(f"{metric}: {value}")

    print(
        f"Blocking generation time: "
        f"{results['blocking_generation_time_seconds']} seconds"
    )

    print("\nMATCHING QUALITY EVALUATION")
    print("=" * 60)
    print(f"Accepted candidate pairs: {results['total_candidates']}")

    for title, metrics in [
        ("ALL CANDIDATES", results["all_candidate_metrics"]),
        ("WEAK MATCHES ONLY", results["weak_match_metrics"]),
        ("POSSIBLE MATCHES ONLY", results["possible_match_metrics"]),
        ("POSSIBLE + STRONG MATCHES", results["possible_or_strong_metrics"]),
        ("STRONG MATCHES ONLY", results["strong_match_metrics"]),
    ]:
        print(f"\n{title}")
        print("-" * 60)

        for metric, value in metrics.items():
            print(f"{metric}: {value}")

    print(
        "\nNote: Candidate metrics count pairs outside the labelled "
        "genuine pairs as false positives. Since not every possible "
        "pair is labelled, these figures are indicative."
    )

    print("\nLABELLED EVALUATION SUMMARY")
    print("=" * 60)
    print(f"Genuine duplicate recall: {results['positive_recall']}")
    print(
        "Precision on labelled positive/negative pairs only: "
        f"{results['labelled_precision']}"
    )

    print("\nHARD-NEGATIVE EVALUATION")
    print("=" * 60)

    hard = results["hard_negative_results"]

    print(f"Total labelled hard negatives: {hard['total_hard_negative_pairs']}")
    print(f"Accepted as candidate matches: {hard['accepted_negative_pairs']}")
    print(f"Correctly rejected: {hard['rejected_negative_pairs']}")
    print(
        f"Hard-negative false-positive rate: "
        f"{hard['negative_false_positive_rate']}"
    )
    print(
        f"Hard-negative rejection rate: "
        f"{hard['negative_rejection_rate']}"
    )

    print("\nAccepted hard negatives by classification:")
    if hard["accepted_by_classification"]:
        for classification, count in sorted(
            hard["accepted_by_classification"].items()
        ):
            print(f"  {classification}: {count}")
    else:
        print("  None")

    print("\nHARD-NEGATIVE SCENARIO SUMMARY")
    print("-" * 60)

    for scenario, values in sorted(hard["scenario_summary"].items()):
        print(
            f"{scenario}: "
            f"{values['accepted_pairs']}/{values['total_pairs']} accepted "
            f"({values['acceptance_rate']} acceptance rate)"
        )

    print_evidence_analysis(results["evidence_analysis"])

    print("\nBLOCKED VS EXHAUSTIVE MATCHING")
    print("=" * 60)

    print(
        f"Blocked matching time: "
        f"{results['blocked_matching_time_seconds']} seconds"
    )
    print(
        f"Exhaustive matching time: "
        f"{results['exhaustive_matching_time_seconds']} seconds"
    )
    print(
        f"Exhaustive accepted candidates: "
        f"{results['exhaustive_accepted_candidates']}"
    )
    print(
        f"Matching results preserved: "
        f"{results['matching_results_preserved']}"
    )

    if results["blocked_matching_time_seconds"] > 0:
        speedup = (
            results["exhaustive_matching_time_seconds"]
            / results["blocked_matching_time_seconds"]
        )
        print(f"Observed speedup: {speedup:.2f}x")

    print("\nUNLABELLED CANDIDATE ANALYSIS")
    print("=" * 60)

    unlabelled_candidates = results["unlabelled_candidate_pairs"]

    print(
        f"Candidate pairs without a ground-truth label: "
        f"{len(unlabelled_candidates)}"
    )
    print(
        "These pairs are not automatically false positives; "
        "their true duplicate status is unknown."
    )

    print("\nGENUINE PAIRS NOT CLASSIFIED STRONG")
    print("=" * 60)

    missed_matches = results["missed_strong_matches"]

    print(
        "Total genuine pairs not classified STRONG: "
        f"{len(missed_matches)}"
    )

    print("\nBLOCKING MISS ANALYSIS")
    print("=" * 60)

    missed_blocking_pairs = results["missed_blocking_pairs"]

    print(f"Genuine pairs missed by blocking: {len(missed_blocking_pairs)}")


if __name__ == "__main__":
    print_evaluation_report()