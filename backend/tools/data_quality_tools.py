"""Read-only data-quality tools exposed to the AI agent."""

from backend.data_quality.profiler import (
    get_data_quality_profile,
    get_duplicate_contact_profile,
)


def profile_patient_data() -> dict:
    """
    Return patient data-quality and duplicate-contact metrics.

    This tool is read-only. It delegates profiling to the existing
    data-quality module and does not modify database records.
    """

    data_quality = get_data_quality_profile()
    duplicate_contacts = get_duplicate_contact_profile()

    return {
        "data_quality": data_quality,
        "duplicate_contacts": duplicate_contacts,
    }
