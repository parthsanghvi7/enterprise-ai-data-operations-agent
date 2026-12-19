import backend.tools.data_quality_tools as data_quality_tools


def test_profile_patient_data_returns_both_profiles(monkeypatch):
    expected_quality_profile = {
        "total_records": 100,
        "missing_phone": 5,
        "invalid_phone": 3,
        "missing_email": 8,
        "missing_dob": 0,
        "future_dob": 0,
        "field_quality": {
            "phone": {
                "VALID": 92,
                "MISSING": 5,
                "INVALID": 3,
            }
        },
    }

    expected_duplicate_profile = {
        "phone": {
            "duplicate_groups": 10,
            "affected_records": 20,
            "cross_source_groups": 8,
        },
        "email": {
            "duplicate_groups": 7,
            "affected_records": 14,
            "cross_source_groups": 6,
        },
    }

    monkeypatch.setattr(
        data_quality_tools,
        "get_data_quality_profile",
        lambda: expected_quality_profile,
    )

    monkeypatch.setattr(
        data_quality_tools,
        "get_duplicate_contact_profile",
        lambda: expected_duplicate_profile,
    )

    result = data_quality_tools.profile_patient_data()

    assert result == {
        "data_quality": expected_quality_profile,
        "duplicate_contacts": expected_duplicate_profile,
    }


def test_profile_patient_data_calls_both_profiler_functions(monkeypatch):
    calls = {
        "data_quality": 0,
        "duplicate_contacts": 0,
    }

    def fake_data_quality_profile():
        calls["data_quality"] += 1
        return {"total_records": 100}

    def fake_duplicate_contact_profile():
        calls["duplicate_contacts"] += 1
        return {"phone": {}, "email": {}}

    monkeypatch.setattr(
        data_quality_tools,
        "get_data_quality_profile",
        fake_data_quality_profile,
    )

    monkeypatch.setattr(
        data_quality_tools,
        "get_duplicate_contact_profile",
        fake_duplicate_contact_profile,
    )

    data_quality_tools.profile_patient_data()

    assert calls == {
        "data_quality": 1,
        "duplicate_contacts": 1,
    }


def test_profile_patient_data_does_not_suppress_profiler_errors(monkeypatch):
    def raise_database_error():
        raise RuntimeError("Database connection failed")

    monkeypatch.setattr(
        data_quality_tools,
        "get_data_quality_profile",
        raise_database_error,
    )

    monkeypatch.setattr(
        data_quality_tools,
        "get_duplicate_contact_profile",
        lambda: {"phone": {}, "email": {}},
    )

    try:
        data_quality_tools.profile_patient_data()
    except RuntimeError as error:
        assert str(error) == "Database connection failed"
    else:
        raise AssertionError("Expected the profiler error to propagate.")
