from collections import defaultdict
from itertools import combinations

from rapidfuzz import fuzz

from backend.data_quality.normalization import normalize_patient_record


MATCH_WEIGHTS = {
    "name": 0.30,
    "date_of_birth": 0.20,
    "phone": 0.20,
    "email": 0.25,
    "gender": 0.05,
}

MINIMUM_CANDIDATE_SCORE = 0.60
MINIMUM_EVIDENCE_COVERAGE = 0.70

WEAK_MATCH_THRESHOLD = 0.60
POSSIBLE_MATCH_THRESHOLD = 0.70
STRONG_MATCH_THRESHOLD = 0.80


def compare_names(
    name_a: str | None,
    name_b: str | None,
) -> float | None:
    if not name_a or not name_b:
        return None

    similarity = fuzz.token_sort_ratio(name_a, name_b)
    return similarity / 100


def compare_dates(dob_a, dob_b) -> float | None:
    if not dob_a or not dob_b:
        return None

    if dob_a == dob_b:
        return 1.0

    difference = abs((dob_a - dob_b).days)

    if 364 <= difference <= 366:
        return 0.65

    return 0.0


def compare_exact_values(
    value_a,
    value_b,
) -> float | None:
    if not value_a or not value_b:
        return None

    return 1.0 if value_a == value_b else 0.0


def calculate_match_score(
    patient_a: dict,
    patient_b: dict,
) -> dict:
    feature_scores = {
        "name": compare_names(
            patient_a["full_name"],
            patient_b["full_name"],
        ),
        "date_of_birth": compare_dates(
            patient_a["date_of_birth"],
            patient_b["date_of_birth"],
        ),
        "phone": compare_exact_values(
            patient_a["phone"],
            patient_b["phone"],
        ),
        "email": compare_exact_values(
            patient_a["email"],
            patient_b["email"],
        ),
        "gender": compare_exact_values(
            patient_a["gender"],
            patient_b["gender"],
        ),
    }

    weighted_score = sum(
        MATCH_WEIGHTS[feature] * feature_score
        for feature, feature_score in feature_scores.items()
        if feature_score is not None
    )

    evidence_coverage = sum(
        MATCH_WEIGHTS[feature]
        for feature, feature_score in feature_scores.items()
        if feature_score is not None
    )

    if evidence_coverage > 0:
        normalized_score = weighted_score / evidence_coverage
    else:
        normalized_score = 0.0

    return {
        "match_score": round(normalized_score, 4),
        "evidence_coverage": round(evidence_coverage, 4),
        "feature_scores": feature_scores,
    }


def classify_match(score: float) -> str:
    """Classify a scored pair using the configured score bands."""

    if score >= STRONG_MATCH_THRESHOLD:
        return "STRONG"

    if score >= POSSIBLE_MATCH_THRESHOLD:
        return "POSSIBLE"

    if score >= WEAK_MATCH_THRESHOLD:
        return "WEAK"

    return "BELOW_THRESHOLD"


def _get_record_key(record: dict) -> tuple:
    """Return the source-qualified identity of a patient record."""

    source_id = record.get("source_system_id")
    patient_id = record.get("source_patient_id")

    if source_id is None or patient_id is None:
        raise ValueError(
            "Every patient record must have source_system_id "
            "and source_patient_id."
        )

    return source_id, patient_id


def _normalize_records(records: list[dict]) -> dict:
    """Normalize records and index them by source-qualified identity."""

    normalized_records = {}

    for raw_record in records:
        record = normalize_patient_record(raw_record)
        record_key = _get_record_key(record)

        if record_key in normalized_records:
            raise ValueError(
                f"Duplicate patient record identity: {record_key}"
            )

        normalized_records[record_key] = record

    return normalized_records


def _get_blocking_keys(record: dict) -> list[tuple]:
    """
    Generate blocking keys for one normalized patient record.

    A record can belong to multiple blocks. Missing and invalid
    phone/email values are excluded by normalization.
    """

    keys = []

    # Rule 1: exact normalized phone.
    if record["phone"]:
        keys.append(("phone", record["phone"]))

    # Rule 2: exact normalized email.
    if record["email"]:
        keys.append(("email", record["email"]))

    # Rule 3: first token of first name + last name.
    first_name = record["first_name"]
    last_name = record["last_name"]

    if first_name and last_name:
        first_name_token = first_name.split()[0]

        keys.append((
            "first_name_last_name",
            first_name_token,
            last_name,
        ))

    # Rule 4: last name + DOB year, allowing adjacent years.
    dob = record["date_of_birth"]

    if last_name and dob:
        for year_offset in (-1, 0, 1):
            keys.append((
                "last_name_dob_year",
                last_name,
                dob.year + year_offset,
            ))

    return keys


def generate_blocked_pairs(records: list[dict]) -> list[dict]:
    """
    Generate unique cross-source candidate pairs using blocking.

    A pair is generated if it shares at least one blocking key.
    The same pair discovered by multiple rules is retained once.
    """

    normalized_records = _normalize_records(records)

    blocks = defaultdict(list)

    # Assign records to their applicable blocks.
    for record_key, record in normalized_records.items():
        for blocking_key in _get_blocking_keys(record):
            blocks[blocking_key].append(record_key)

    # Store each unique pair and all rules that discovered it.
    candidate_pairs = {}

    for blocking_key, record_keys in blocks.items():
        blocking_rule = blocking_key[0]

        for record_key_a, record_key_b in combinations(
            record_keys, 2
        ):
            # Only compare records from different source systems.
            if record_key_a[0] == record_key_b[0]:
                continue

            # Stable ordering prevents duplicate pair entries.
            pair_key = tuple(sorted(
                [record_key_a, record_key_b],
                key=lambda key: (str(key[0]), str(key[1])),
            ))

            if pair_key not in candidate_pairs:
                candidate_pairs[pair_key] = set()

            candidate_pairs[pair_key].add(blocking_rule)

    blocked_pairs = []

    for pair_key, blocking_rules in candidate_pairs.items():
        record_key_a, record_key_b = pair_key

        blocked_pairs.append({
            "patient_a": normalized_records[record_key_a],
            "patient_b": normalized_records[record_key_b],
            "blocking_rules": sorted(blocking_rules),
        })

    return blocked_pairs


def get_blocking_statistics(records: list[dict]) -> dict:
    """Measure candidate reduction compared with exhaustive comparison."""

    normalized_records = _normalize_records(records)

    source_counts = defaultdict(int)

    for record in normalized_records.values():
        source_counts[record["source_system_id"]] += 1

    source_sizes = list(source_counts.values())

    total_possible_pairs = sum(
        count_a * count_b
        for count_a, count_b in combinations(source_sizes, 2)
    )

    blocked_pairs = generate_blocked_pairs(records)
    blocked_pair_count = len(blocked_pairs)

    reduction_percentage = (
        (
            (total_possible_pairs - blocked_pair_count)
            / total_possible_pairs
        ) * 100
        if total_possible_pairs > 0
        else 0.0
    )

    return {
        "total_possible_pairs": total_possible_pairs,
        "blocked_pairs": blocked_pair_count,
        "comparisons_avoided": (
            total_possible_pairs - blocked_pair_count
        ),
        "reduction_percentage": round(reduction_percentage, 2),
    }


def find_match_candidates(
    records: list[dict],
    minimum_score: float = MINIMUM_CANDIDATE_SCORE,
    minimum_evidence_coverage: float = MINIMUM_EVIDENCE_COVERAGE,
    use_blocking: bool = True,
) -> list[dict]:
    if not 0 <= minimum_score <= 1:
        raise ValueError("minimum_score must be between 0 and 1.")

    if not 0 <= minimum_evidence_coverage <= 1:
        raise ValueError(
            "minimum_evidence_coverage must be between 0 and 1."
        )

    if use_blocking:
        comparison_pairs = generate_blocked_pairs(records)
    else:
        normalized_records = list(
            _normalize_records(records).values()
        )

        records_by_source = defaultdict(list)

        for record in normalized_records:
            records_by_source[record["source_system_id"]].append(
                record
            )

        comparison_pairs = []

        source_groups = list(records_by_source.values())

        for group_a, group_b in combinations(source_groups, 2):
            for patient_a in group_a:
                for patient_b in group_b:
                    comparison_pairs.append({
                        "patient_a": patient_a,
                        "patient_b": patient_b,
                        "blocking_rules": [],
                    })

    candidates = []

    for pair in comparison_pairs:
        patient_a = pair["patient_a"]
        patient_b = pair["patient_b"]

        result = calculate_match_score(patient_a, patient_b)

        if result["evidence_coverage"] < minimum_evidence_coverage:
            continue

        if result["match_score"] < minimum_score:
            continue

        candidates.append({
            "patient_a": {
                "source_system_id": patient_a["source_system_id"],
                "source_patient_id": patient_a["source_patient_id"],
            },
            "patient_b": {
                "source_system_id": patient_b["source_system_id"],
                "source_patient_id": patient_b["source_patient_id"],
            },
            "match_score": result["match_score"],
            "classification": classify_match(
                result["match_score"]
            ),
            "evidence_coverage": result["evidence_coverage"],
            "feature_scores": result["feature_scores"],
            "blocking_rules": pair["blocking_rules"],
        })

    candidates.sort(
        key=lambda candidate: candidate["match_score"],
        reverse=True,
    )

    return candidates