"""Read-only review-queue tools exposed to the AI agent."""

from datetime import date, datetime
from decimal import Decimal

from backend.database.review_queue_repository import (
    get_pending_review_cases,
)


def _make_json_compatible(value):
    """
    Convert database values into JSON-compatible Python values.

    PostgreSQL results can contain datetime and Decimal objects,
    which cannot be passed directly to JSON-based model tools.
    """

    if isinstance(value, (datetime, date)):
        return value.isoformat()

    if isinstance(value, Decimal):
        return float(value)

    if isinstance(value, dict):
        return {
            str(key): _make_json_compatible(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple)):
        return [
            _make_json_compatible(item)
            for item in value
        ]

    return value


def list_pending_review_cases(limit: int = 50) -> dict:
    """
    Return duplicate review cases awaiting human review.

    This tool is read-only. It does not make review decisions
    or modify review cases.
    """

    cases = get_pending_review_cases(limit=limit)

    compatible_cases = _make_json_compatible(cases)

    return {
        "count": len(compatible_cases),
        "cases": compatible_cases,
    }
