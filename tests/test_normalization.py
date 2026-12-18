from datetime import date

from backend.data_quality.normalization import (
    normalize_text,
    normalize_name,
    normalize_phone,
    normalize_email,
    normalize_dob,
    normalize_patient_record,
)


def test_normalize_text():
    assert normalize_text("  JOHN   SMITH ") == "john smith"
    assert normalize_text(None) is None


def test_normalize_name():
    assert normalize_name(" JOHN Smith ") == "john smith"
    assert normalize_name(None) is None


def test_normalize_phone():
    assert normalize_phone("987-654-3210") == "9876543210"
    assert normalize_phone("12345") is None
    assert normalize_phone(None) is None


def test_normalize_email():
    assert normalize_email(" JOHN@GMAIL.COM ") == "john@gmail.com"


def test_normalize_dob():
    assert normalize_dob("1990-05-20") == date(1990, 5, 20)
    assert normalize_dob("invalid-date") is None


def test_normalize_patient_record():
    record = {
        "source_system_id": 1,
        "source_patient_id": "S1-00001",
        "first_name": " JOHN ",
        "middle_name": None,
        "last_name": " SMITH ",
        "date_of_birth": "1990-05-20",
        "gender": "Male",
        "phone": "987-654-3210",
        "email": " JOHN@GMAIL.COM ",
    }

    normalized = normalize_patient_record(record)

    assert normalized["full_name"] == "john smith"
    assert normalized["phone"] == "9876543210"
    assert normalized["email"] == "john@gmail.com"
    assert normalized["date_of_birth"] == date(1990, 5, 20)


def test_phone_field_quality_statuses():
    valid_record = normalize_patient_record({"phone": "+91 98765-43210"})
    missing_record = normalize_patient_record({"phone": None})
    invalid_record = normalize_patient_record({"phone": "12345"})

    assert valid_record["phone"] == "9876543210"
    assert valid_record["field_quality"]["phone"] == "VALID"

    assert missing_record["phone"] is None
    assert missing_record["field_quality"]["phone"] == "MISSING"

    assert invalid_record["phone"] is None
    assert invalid_record["field_quality"]["phone"] == "INVALID"


def test_email_field_quality_statuses():
    valid_record = normalize_patient_record(
        {"email": " JOHN@EXAMPLE.COM "}
    )
    missing_record = normalize_patient_record({"email": None})
    invalid_record = normalize_patient_record(
        {"email": "invalid-email"}
    )

    assert valid_record["email"] == "john@example.com"
    assert valid_record["field_quality"]["email"] == "VALID"

    assert missing_record["email"] is None
    assert missing_record["field_quality"]["email"] == "MISSING"

    assert invalid_record["email"] is None
    assert invalid_record["field_quality"]["email"] == "INVALID"


def test_dob_field_quality_statuses():
    valid_record = normalize_patient_record(
        {"date_of_birth": "1990-05-20"}
    )
    missing_record = normalize_patient_record(
        {"date_of_birth": None}
    )
    invalid_record = normalize_patient_record(
        {"date_of_birth": "20-05-1990"}
    )

    assert valid_record["date_of_birth"] == date(1990, 5, 20)
    assert valid_record["field_quality"]["date_of_birth"] == "VALID"

    assert missing_record["date_of_birth"] is None
    assert missing_record["field_quality"]["date_of_birth"] == "MISSING"

    assert invalid_record["date_of_birth"] is None
    assert invalid_record["field_quality"]["date_of_birth"] == "INVALID"


def test_name_field_quality_statuses():
    valid_record = normalize_patient_record(
        {"first_name": "John", "last_name": "Smith"}
    )
    missing_record = normalize_patient_record(
        {"first_name": None, "last_name": None}
    )
    invalid_record = normalize_patient_record(
        {"first_name": "12345", "last_name": None}
    )

    assert valid_record["full_name"] == "john smith"
    assert valid_record["field_quality"]["full_name"] == "VALID"

    assert missing_record["full_name"] is None
    assert missing_record["field_quality"]["full_name"] == "MISSING"

    assert invalid_record["full_name"] is None
    assert invalid_record["field_quality"]["first_name"] == "INVALID"
    assert invalid_record["field_quality"]["full_name"] == "INVALID"