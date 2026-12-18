import re
from datetime import date


EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
PHONE_ALLOWED_CHARACTERS = r"^[0-9\s()+.-]+$"


def _has_value(value) -> bool:
    """Return True when a value is supplied and is not blank."""
    if value is None:
        return False

    return bool(str(value).strip())


def normalize_text(value: str | None) -> str | None:
    if not value:
        return None

    normalized = value.strip().lower()
    normalized = re.sub(r"\s+", " ", normalized)

    return normalized or None


def _normalize_name_with_status(value: str | None) -> tuple[str | None, str]:
    if not _has_value(value):
        return None, "MISSING"

    normalized = normalize_text(value)

    if not normalized:
        return None, "INVALID"

    normalized = re.sub(r"[^a-z\s]", "", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()

    if not normalized:
        return None, "INVALID"

    return normalized, "VALID"


def normalize_name(value: str | None) -> str | None:
    normalized, _ = _normalize_name_with_status(value)
    return normalized


def _normalize_phone_with_status(value: str | None) -> tuple[str | None, str]:
    if not _has_value(value):
        return None, "MISSING"

    raw_value = str(value).strip()

    # Allow common phone-number formatting characters,
    # but reject alphabetic characters and other unexpected symbols.
    if not re.fullmatch(PHONE_ALLOWED_CHARACTERS, raw_value):
        return None, "INVALID"

    digits = re.sub(r"\D", "", raw_value)

    # Accept Indian numbers with or without the country code.
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]

    # This project currently uses a 10-digit phone-number rule.
    if len(digits) != 10:
        return None, "INVALID"

    return digits, "VALID"


def normalize_phone(value: str | None) -> str | None:
    normalized, _ = _normalize_phone_with_status(value)
    return normalized


def _normalize_email_with_status(value: str | None) -> tuple[str | None, str]:
    if not _has_value(value):
        return None, "MISSING"

    normalized = normalize_text(value)

    if not normalized:
        return None, "INVALID"

    if not re.fullmatch(EMAIL_PATTERN, normalized):
        return None, "INVALID"

    return normalized, "VALID"


def normalize_email(value: str | None) -> str | None:
    normalized, _ = _normalize_email_with_status(value)
    return normalized


def _normalize_dob_with_status(
    value: str | date | None,
) -> tuple[date | None, str]:
    if not _has_value(value):
        return None, "MISSING"

    if isinstance(value, date):
        return value, "VALID"

    try:
        normalized = date.fromisoformat(str(value))
        return normalized, "VALID"
    except (ValueError, TypeError):
        return None, "INVALID"


def normalize_dob(value: str | date | None) -> date | None:
    normalized, _ = _normalize_dob_with_status(value)
    return normalized


def normalize_patient_record(record: dict) -> dict:
    first_name, first_name_status = _normalize_name_with_status(
        record.get("first_name")
    )

    middle_name, middle_name_status = _normalize_name_with_status(
        record.get("middle_name")
    )

    last_name, last_name_status = _normalize_name_with_status(
        record.get("last_name")
    )

    date_of_birth, dob_status = _normalize_dob_with_status(
        record.get("date_of_birth")
    )

    phone, phone_status = _normalize_phone_with_status(
        record.get("phone")
    )

    email, email_status = _normalize_email_with_status(
        record.get("email")
    )

    raw_gender = record.get("gender")
    gender = normalize_text(raw_gender)

    gender_status = "PRESENT" if gender else "MISSING"

    name_parts = [
        part
        for part in [first_name, middle_name, last_name]
        if part
    ]

    full_name = " ".join(name_parts) or None

    # The combined name is valid if at least one name component
    # was successfully normalized.
    if full_name:
        full_name_status = "VALID"
    elif any(
        status == "INVALID"
        for status in [
            first_name_status,
            middle_name_status,
            last_name_status,
        ]
    ):
        full_name_status = "INVALID"
    else:
        full_name_status = "MISSING"

    return {
        "source_system_id": record.get("source_system_id"),
        "source_patient_id": record.get("source_patient_id"),
        "first_name": first_name,
        "middle_name": middle_name,
        "last_name": last_name,
        "full_name": full_name,
        "date_of_birth": date_of_birth,
        "gender": gender,
        "phone": phone,
        "email": email,
        "field_quality": {
            "first_name": first_name_status,
            "middle_name": middle_name_status,
            "last_name": last_name_status,
            "full_name": full_name_status,
            "date_of_birth": dob_status,
            "phone": phone_status,
            "email": email_status,
            "gender": gender_status
        },
    }