from backend.data_quality.profiler import (
    get_data_quality_profile,
    get_duplicate_contact_profile,
)


def test_data_quality_profile():

    profile = get_data_quality_profile()

    assert profile["total_records"] == 1150
    assert profile["missing_phone"] == 50
    assert profile["invalid_phone"] == 30
    assert profile["missing_email"] == 80
    assert profile["missing_dob"] == 0
    assert profile["future_dob"] == 0


def test_duplicate_contact_profile():

    duplicates = get_duplicate_contact_profile()

    phone = duplicates["phone"]
    email = duplicates["email"]

    assert phone["duplicate_groups"] == 61
    assert phone["affected_records"] == 122
    assert phone["cross_source_groups"] == 61

    assert email["duplicate_groups"] == 54
    assert email["affected_records"] == 108
    assert email["cross_source_groups"] == 54


def test_field_quality_profile():

    profile = get_data_quality_profile()
    field_quality = profile["field_quality"]

    # Phone quality
    assert field_quality["phone"]["MISSING"] == 50
    assert field_quality["phone"]["INVALID"] == 30
    assert field_quality["phone"]["VALID"] == 1070

    # Email quality
    assert field_quality["email"]["MISSING"] == 80
    assert (
        field_quality["email"]["VALID"]
        + field_quality["email"]["INVALID"]
        == 1070
    )

    # DOB quality
    assert field_quality["date_of_birth"]["MISSING"] == 0
    assert field_quality["date_of_birth"]["VALID"] == 1150

    # Every profiled field should account for all records.
    for field, statuses in field_quality.items():
        assert sum(statuses.values()) == 1150