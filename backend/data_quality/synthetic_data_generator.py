import json
import random
import uuid

from datetime import date, timedelta
from pathlib import Path

from faker import Faker


fake = Faker("en_IN")

Faker.seed(42)
random.seed(42)


BASE_RECORD_COUNT = 1000
DUPLICATE_PAIR_COUNT = 50
HARD_NEGATIVE_PAIR_COUNT = 50

SOURCE_DISTRIBUTION = {
    1: 400,
    2: 350,
    3: 250,
}

HARD_NEGATIVE_SCENARIOS = [
    "shared_phone",
    "same_name_different_dob",
    "similar_name_same_dob",
    "same_dob_gender",
    "shared_email",
    "similar_name_shared_phone",
]


def generate_patient():
    """Generate one synthetic patient record."""

    return {
        "first_name": fake.first_name(),
        "middle_name": random.choice(
            [fake.first_name(), None, None]
        ),
        "last_name": fake.last_name(),
        "date_of_birth": fake.date_of_birth(
            minimum_age=1,
            maximum_age=95
        ),
        "gender": random.choice(
            ["Male", "Female", "Other"]
        ),
        "phone": fake.numerify("##########"),
        "email": fake.email(),
        "address": fake.street_address(),
        "city": fake.city(),
        "state": fake.state(),
        "postal_code": fake.postcode(),
    }


def introduce_name_variation(record):
    """Introduce a name variation."""

    if record["middle_name"]:
        record["first_name"] += (
            " " + record["middle_name"][0]
        )
    else:
        record["first_name"] += " K"

    record["middle_name"] = None


def assign_record_identity(
    record,
    source_id,
    source_patient_counters
):
    """Assign a unique source-qualified patient identity."""

    source_patient_counters[source_id] += 1

    record["source_system_id"] = source_id

    record["source_patient_id"] = (
        f"S{source_id}-"
        f"{source_patient_counters[source_id]:05d}"
    )

    return record




def apply_dob_offset_without_future_date(
    patient_a,
    patient_b,
    offset
):
    """
    Apply a DOB difference while ensuring neither DOB
    is later than the current date.
    """

    latest_base_dob = date.today() - offset

    # Move Patient A's DOB back if the offset would
    # otherwise push Patient B's DOB into the future.
    if patient_a["date_of_birth"] > latest_base_dob:
        patient_a["date_of_birth"] = latest_base_dob

    patient_b["date_of_birth"] = (
        patient_a["date_of_birth"] + offset
    )



def generate_hard_negative_pair(
    scenario,
    source_patient_counters,
    pair_index
):
    """
    Generate two different patients with deliberately
    similar or shared demographic information.
    """

    patient_a = generate_patient()
    patient_b = generate_patient()

    # Keep the two records in different source systems.
    source_a = 1
    source_b = 2 if pair_index % 2 == 0 else 3

    if scenario == "shared_phone":

        # Same phone, but different names and DOBs.
        patient_b["phone"] = patient_a["phone"]

        patient_a["email"] = fake.email()
        patient_b["email"] = fake.email()

    elif scenario == "same_name_different_dob":

        # Identical names, substantially different DOBs.
        patient_b["first_name"] = patient_a["first_name"]
        patient_b["middle_name"] = patient_a["middle_name"]
        patient_b["last_name"] = patient_a["last_name"]

        apply_dob_offset_without_future_date(
            patient_a,
            patient_b,
            timedelta(days=3650)
        )

    elif scenario == "similar_name_same_dob":

        # Similar first names, identical last name and DOB.
        patient_a["first_name"] = "Aarav"
        patient_b["first_name"] = "Aarav K"

        patient_a["middle_name"] = None
        patient_b["middle_name"] = None

        patient_a["last_name"] = "Sharma"
        patient_b["last_name"] = "Sharma"

        patient_b["date_of_birth"] = patient_a["date_of_birth"]
        patient_b["gender"] = patient_a["gender"]

    elif scenario == "same_dob_gender":

        # Same DOB, gender and surname, but different first names.
        patient_a["first_name"] = "Rahul"
        patient_b["first_name"] = "Rohan"

        patient_a["middle_name"] = None
        patient_b["middle_name"] = None

        patient_a["last_name"] = "Mehta"
        patient_b["last_name"] = "Mehta"

        patient_b["date_of_birth"] = patient_a["date_of_birth"]
        patient_b["gender"] = patient_a["gender"]

    elif scenario == "shared_email":

        # Shared email, but unrelated names and DOBs.
        patient_b["email"] = patient_a["email"]

        patient_a["phone"] = fake.numerify("##########")
        patient_b["phone"] = fake.numerify("##########")

    elif scenario == "similar_name_shared_phone":

        # Similar names and shared phone, but different DOBs.
        patient_a["first_name"] = "Ankit"
        patient_b["first_name"] = "Ankith"

        patient_a["middle_name"] = None
        patient_b["middle_name"] = None

        patient_a["last_name"] = "Patel"
        patient_b["last_name"] = "Patel"

        patient_b["phone"] = patient_a["phone"]

        apply_dob_offset_without_future_date(
            patient_a,
            patient_b,
            timedelta(days=1825)
        )

    patient_a = assign_record_identity(
        patient_a,
        source_a,
        source_patient_counters
    )

    patient_b = assign_record_identity(
        patient_b,
        source_b,
        source_patient_counters
    )

    pair = {
        "pair_id": str(uuid.uuid4()),
        "scenario": scenario,
        "patient_a": {
            "source_system_id": patient_a["source_system_id"],
            "source_patient_id": patient_a["source_patient_id"],
        },
        "patient_b": {
            "source_system_id": patient_b["source_system_id"],
            "source_patient_id": patient_b["source_patient_id"],
        },
        "is_duplicate": False,
    }

    return [patient_a, patient_b], pair


def generate_dataset():
    """Generate patients, genuine duplicates and hard negatives."""

    patients = []

    source_patient_counters = {
        1: 0,
        2: 0,
        3: 0,
    }

    # Generate 1,000 original records.
    for source_id, count in SOURCE_DISTRIBUTION.items():

        for _ in range(count):

            patient = generate_patient()

            patient = assign_record_identity(
                patient,
                source_id,
                source_patient_counters
            )

            patients.append(patient)

    # Create 50 additional genuine duplicate records.
    duplicate_pairs = []

    for index in range(DUPLICATE_PAIR_COUNT):

        original = patients[index]
        duplicate = original.copy()

        target_source = 2 if index < 35 else 3

        duplicate = assign_record_identity(
            duplicate,
            target_source,
            source_patient_counters
        )

        if index < 40:
            introduce_name_variation(duplicate)

        if index < 10:
            duplicate["date_of_birth"] += timedelta(days=365)

        duplicate_pairs.append({
            "pair_id": str(uuid.uuid4()),
            "original_source_id": original["source_system_id"],
            "original_patient_id": original["source_patient_id"],
            "duplicate_source_id": duplicate["source_system_id"],
            "duplicate_patient_id": duplicate["source_patient_id"],
        })

        patients.append(duplicate)

    # Create 50 hard-negative pairs.
    hard_negative_pairs = []

    scenario_counts = {
        scenario: 0
        for scenario in HARD_NEGATIVE_SCENARIOS
    }

    for index in range(HARD_NEGATIVE_PAIR_COUNT):

        scenario = HARD_NEGATIVE_SCENARIOS[
            index % len(HARD_NEGATIVE_SCENARIOS)
        ]

        negative_records, negative_pair = (
            generate_hard_negative_pair(
                scenario,
                source_patient_counters,
                index
            )
        )

        patients.extend(negative_records)
        hard_negative_pairs.append(negative_pair)

        scenario_counts[scenario] += 1

    # Inject missing phone numbers into the original
    # 1,050 records only, preserving hard-negative signals.
    baseline_record_count = (
        BASE_RECORD_COUNT + DUPLICATE_PAIR_COUNT
    )

    missing_phone_indices = random.sample(
        range(baseline_record_count), 50
    )

    for index in missing_phone_indices:
        patients[index]["phone"] = None

    # Inject invalid phone numbers into different baseline records.
    available_indices = [
        index
        for index in range(baseline_record_count)
        if index not in missing_phone_indices
    ]

    invalid_phone_indices = random.sample(
        available_indices, 30
    )

    for index in invalid_phone_indices:
        patients[index]["phone"] = "12345"

    # Inject missing email addresses into baseline records.
    missing_email_indices = random.sample(
        range(baseline_record_count), 80
    )

    for index in missing_email_indices:
        patients[index]["email"] = None

    return patients, duplicate_pairs, hard_negative_pairs


def save_json(data, filename):

    output_path = Path("data/synthetic") / filename

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with output_path.open(
        "w", encoding="utf-8"
    ) as file:

        json.dump(
            data,
            file,
            indent=4,
            default=str
        )


if __name__ == "__main__":

    patients, duplicate_pairs, hard_negative_pairs = (
        generate_dataset()
    )

    save_json(
        patients,
        "patient_records.json"
    )

    save_json(
        duplicate_pairs,
        "ground_truth.json"
    )

    save_json(
        hard_negative_pairs,
        "hard_negative_ground_truth.json"
    )

    print("Synthetic dataset generated successfully.")

    print(f"Original records: {BASE_RECORD_COUNT}")

    print(f"Genuine duplicate records added: {DUPLICATE_PAIR_COUNT}")

    print(f"Hard-negative pairs added: {HARD_NEGATIVE_PAIR_COUNT}")

    print(f"Hard-negative records added: {HARD_NEGATIVE_PAIR_COUNT * 2}")

    print(f"Total records: {len(patients)}")

    print(f"Genuine duplicate pairs: {len(duplicate_pairs)}")

    print(f"Hard-negative pairs: {len(hard_negative_pairs)}")