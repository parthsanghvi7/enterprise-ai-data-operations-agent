import json

from datetime import date
from pathlib import Path

from sqlalchemy import text

from backend.database.connection import engine


DATA_PATH = Path("data/synthetic/patient_records.json")


def load_synthetic_data():
    """Validate and reload the synthetic patient dataset."""

    if not DATA_PATH.exists():
        raise FileNotFoundError(
            f"Synthetic data file not found: {DATA_PATH}"
        )

    with DATA_PATH.open("r", encoding="utf-8") as file:
        patients = json.load(file)

    if not patients:
        raise ValueError("Synthetic patient dataset is empty.")

    # Validate required fields and record identities before
    # making any changes to PostgreSQL.
    record_keys = set()

    for index, patient in enumerate(patients):

        required_fields = [
            "source_system_id",
            "source_patient_id",
            "first_name",
            "last_name",
            "date_of_birth",
        ]

        for field in required_fields:
            if field not in patient:
                raise ValueError(
                    f"Record {index} is missing required field: {field}"
                )

        record_key = (
            patient["source_system_id"],
            patient["source_patient_id"],
        )

        if record_key in record_keys:
            raise ValueError(
                f"Duplicate patient identity found: {record_key}"
            )

        record_keys.add(record_key)

        # Convert date strings into Python date objects.
        if patient["date_of_birth"]:
            patient["date_of_birth"] = date.fromisoformat(
                patient["date_of_birth"]
            )

    insert_query = text("""
        INSERT INTO patient_records (
            source_system_id,
            source_patient_id,
            first_name,
            middle_name,
            last_name,
            date_of_birth,
            gender,
            phone,
            email,
            address,
            city,
            state,
            postal_code
        )
        VALUES (
            :source_system_id,
            :source_patient_id,
            :first_name,
            :middle_name,
            :last_name,
            :date_of_birth,
            :gender,
            :phone,
            :email,
            :address,
            :city,
            :state,
            :postal_code
        )
    """)

    with engine.begin() as connection:

        # Confirm that every referenced source system exists.
        source_ids = {
            patient["source_system_id"]
            for patient in patients
        }

        existing_source_ids = set(
            connection.execute(
                text("""
                    SELECT source_system_id
                    FROM source_systems
                    WHERE source_system_id = ANY(:source_ids)
                """),
                {"source_ids": list(source_ids)},
            ).scalars().all()
        )

        missing_source_ids = source_ids - existing_source_ids

        if missing_source_ids:
            raise ValueError(
                "Source systems not found in database: "
                f"{sorted(missing_source_ids)}"
            )

        # Reset existing synthetic patient records.
        # Source-system definitions remain untouched.
        connection.execute(
            text("TRUNCATE TABLE patient_records RESTART IDENTITY")
        )

        # Bulk insert all synthetic records.
        connection.execute(insert_query, patients)

        # Verify inserted record count.
        total_records = connection.execute(
            text("SELECT COUNT(*) FROM patient_records")
        ).scalar_one()

        if total_records != len(patients):
            raise RuntimeError(
                f"Expected {len(patients)} records, "
                f"but loaded {total_records}."
            )

        # Verify source-system distribution.
        source_counts = connection.execute(
            text("""
                SELECT source_system_id, COUNT(*) AS record_count
                FROM patient_records
                GROUP BY source_system_id
                ORDER BY source_system_id
            """)
        ).all()

    print("Synthetic patient data loaded successfully.")
    print(f"Records loaded: {total_records}")

    print("\nRecords by source system:")

    for source_id, count in source_counts:
        print(f"Source {source_id}: {count}")


if __name__ == "__main__":
    load_synthetic_data()