from sqlalchemy import text

from backend.database.connection import engine
from backend.data_quality.normalization import normalize_patient_record


QUALITY_STATUSES = ("VALID", "MISSING", "INVALID")

PROFILED_FIELDS = (
    "first_name",
    "middle_name",
    "last_name",
    "full_name",
    "date_of_birth",
    "phone",
    "email",
)


def get_data_quality_profile():
    """
    Calculate patient data-quality metrics.

    Uses the shared normalization logic so profiling and matching
    apply consistent field-validation rules.
    """

    records_query = text("""
        SELECT
            source_system_id,
            source_patient_id,
            first_name,
            middle_name,
            last_name,
            date_of_birth,
            phone,
            email,
            gender
        FROM patient_records;
    """)

    future_dob_query = text("""
        SELECT COUNT(*)
        FROM patient_records
        WHERE date_of_birth > CURRENT_DATE;
    """)

    with engine.connect() as connection:
        records = connection.execute(
            records_query
        ).mappings().all()

        future_dob = connection.execute(
            future_dob_query
        ).scalar_one()

    # Initialize field-quality counters.
    field_quality = {
        field: {
            status: 0
            for status in QUALITY_STATUSES
        }
        for field in PROFILED_FIELDS
    }

    # Apply the shared normalization and validation logic.
    for record in records:
        normalized_record = normalize_patient_record(dict(record))

        for field in PROFILED_FIELDS:
            status = normalized_record["field_quality"][field]
            field_quality[field][status] += 1

    total_records = len(records)

    # Preserve the existing profile keys for backward compatibility.
    profile = {
        "total_records": total_records,
        "missing_phone": field_quality["phone"]["MISSING"],
        "invalid_phone": field_quality["phone"]["INVALID"],
        "missing_email": field_quality["email"]["MISSING"],
        "missing_dob": field_quality["date_of_birth"]["MISSING"],
        "future_dob": future_dob,
        "field_quality": field_quality,
    }

    return profile


def get_duplicate_contact_profile():
    """Calculate duplicate phone and email group metrics."""

    phone_query = text("""
        SELECT
            COUNT(*) AS duplicate_groups,
            COALESCE(SUM(record_count), 0) AS affected_records,
            COUNT(*) FILTER (
                WHERE source_count > 1
            ) AS cross_source_groups
        FROM (
            SELECT
                TRIM(phone) AS normalized_phone,
                COUNT(*) AS record_count,
                COUNT(DISTINCT source_system_id) AS source_count
            FROM patient_records
            WHERE phone IS NOT NULL
              AND TRIM(phone) <> ''
              AND TRIM(phone) ~ '^[0-9]{10}$'
            GROUP BY TRIM(phone)
            HAVING COUNT(*) > 1
        ) duplicate_phones;
    """)

    email_query = text("""
        SELECT
            COUNT(*) AS duplicate_groups,
            COALESCE(SUM(record_count), 0) AS affected_records,
            COUNT(*) FILTER (
                WHERE source_count > 1
            ) AS cross_source_groups
        FROM (
            SELECT
                LOWER(TRIM(email)) AS normalized_email,
                COUNT(*) AS record_count,
                COUNT(DISTINCT source_system_id) AS source_count
            FROM patient_records
            WHERE email IS NOT NULL
              AND TRIM(email) <> ''
            GROUP BY LOWER(TRIM(email))
            HAVING COUNT(*) > 1
        ) duplicate_emails;
    """)

    with engine.connect() as connection:
        phone_result = connection.execute(
            phone_query
        ).mappings().one()

        email_result = connection.execute(
            email_query
        ).mappings().one()

    return {
        "phone": dict(phone_result),
        "email": dict(email_result),
    }


def print_data_quality_report():
    """Print patient data-quality and duplicate-contact reports."""

    profile = get_data_quality_profile()
    duplicates = get_duplicate_contact_profile()

    print("\nPATIENT DATA QUALITY REPORT")
    print("=" * 45)

    print("\nOVERALL DATA QUALITY METRICS")

    for metric, value in profile.items():
        if metric != "field_quality":
            print(f"{metric}: {value}")

    print("\nFIELD-LEVEL QUALITY ANALYSIS")
    print("-" * 45)

    for field, statuses in profile["field_quality"].items():
        print(f"\n{field.upper()}")

        for status, count in statuses.items():
            percentage = (
                (count / profile["total_records"]) * 100
                if profile["total_records"] > 0
                else 0.0
            )

            print(
                f"  {status}: {count} "
                f"({percentage:.2f}%)"
            )

    print("\nDUPLICATE CONTACT ANALYSIS")
    print("=" * 45)

    for contact_type, metrics in duplicates.items():
        print(f"\n{contact_type.upper()}")

        for metric, value in metrics.items():
            print(f"{metric}: {value}")


if __name__ == "__main__":
    print_data_quality_report()