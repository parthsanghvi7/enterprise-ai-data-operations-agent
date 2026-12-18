import json
from pathlib import Path

from backend.data_quality.matching import find_match_candidates


def main():
    data_path = Path("data/synthetic/patient_records.json")

    with data_path.open("r", encoding="utf-8") as file:
        records = json.load(file)

    candidates = find_match_candidates(records)

    strong = sum(
        candidate["classification"] == "STRONG"
        for candidate in candidates
    )

    possible = sum(
        candidate["classification"] == "POSSIBLE"
        for candidate in candidates
    )

    weak = sum(
        candidate["classification"] == "WEAK"
        for candidate in candidates
    )

    print("\nPATIENT MATCHING REPORT")
    print("=" * 45)

    print(f"Total patient records: {len(records)}")
    print(f"Candidate pairs identified: {len(candidates)}")
    print(f"Strong matches: {strong}")
    print(f"Possible matches: {possible}")
    print(f"Weak matches: {weak}")

    print("\nTOP 10 CANDIDATES")
    print("=" * 45)

    for candidate in candidates[:10]:
        print(json.dumps(candidate, indent=2))


if __name__ == "__main__":
    main()