"""Read-only review-queue tools exposed to the AI agent."""

from datetime import date, datetime
from decimal import Decimal

from backend.database.review_queue_repository import (
    get_pending_review_cases,
)


# Only these fields are necessary for the AI agent to
# summarize and prioritize pending review cases.
AGENT_REVIEW_CASE_FIELDS = (
    "review_case_id",
    "match_score",
    "classification",
    "evidence_coverage",
    "blocking_rules",
    "review_status",
    "created_at",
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


def _project_review_case_for_agent(case: dict) -> dict:
    """
    Return only the explicitly approved fields for agent access.

    Patient identifiers, investigation reports, reviewer details,
    decision notes, and other internal database fields are excluded.
    """

    projected_case = {
        field: case[field]
        for field in AGENT_REVIEW_CASE_FIELDS
        if field in case
    }

    return _make_json_compatible(projected_case)


def list_pending_review_cases(limit: int = 50) -> dict:
    """
    Return pending duplicate review cases with minimal information.

    This tool is read-only. It does not make review decisions
    or modify review cases.

    Only an explicit allowlist of fields is returned to the agent.
    """

    cases = get_pending_review_cases(limit=limit)

    projected_cases = [
        _project_review_case_for_agent(case)
        for case in cases
    ]

    return {
        "count": len(projected_cases),
        "cases": projected_cases,
    }