"""Read-only investigation tools for existing duplicate review cases."""

import math
from collections.abc import Mapping
from typing import Any, Callable

from backend.database.review_queue_repository import get_review_case
from backend.knowledge.retriever import retrieve_knowledge


DEFAULT_POLICY_TOP_K = 5
MAX_QUESTION_LENGTH = 1000

POLICY_CONTENT_TRUST_LABEL = "untrusted_reference_material"


def _validate_review_case_id(review_case_id: int) -> None:
    """Require a positive integer review-case ID."""

    if (
        isinstance(review_case_id, bool)
        or not isinstance(review_case_id, int)
        or review_case_id <= 0
    ):
        raise ValueError("review_case_id must be a positive integer.")


def _validate_question(question: str) -> str:
    """Validate and normalize the investigation question."""

    if not isinstance(question, str):
        raise ValueError("question must be a string.")

    normalized_question = question.strip()

    if not normalized_question:
        raise ValueError("question cannot be empty.")

    if len(normalized_question) > MAX_QUESTION_LENGTH:
        raise ValueError(
            f"question must not exceed {MAX_QUESTION_LENGTH} characters."
        )

    return normalized_question


def _project_patient_identity(patient: Any, label: str) -> dict:
    """Return only the source-qualified patient identifier."""

    if not isinstance(patient, Mapping):
        raise ValueError(
            f"The saved investigation report has an invalid {label} identity."
        )

    source_system_id = patient.get("source_system_id")
    source_patient_id = patient.get("source_patient_id")

    if (
        isinstance(source_system_id, bool)
        or not isinstance(source_system_id, int)
        or source_system_id <= 0
    ):
        raise ValueError(
            f"The saved investigation report has an invalid {label} source system ID."
        )

    if (
        not isinstance(source_patient_id, str)
        or not source_patient_id.strip()
    ):
        raise ValueError(
            f"The saved investigation report has an invalid {label} patient ID."
        )

    return {
        "source_system_id": source_system_id,
        "source_patient_id": source_patient_id,
    }


def _project_feature_evidence(feature_evidence: Any) -> dict:
    """Exclude original and normalized patient values from model output."""

    if not isinstance(feature_evidence, Mapping):
        raise ValueError(
            "The saved investigation report has invalid feature evidence."
        )

    projected_evidence = {}

    for feature_name, evidence in feature_evidence.items():
        if not isinstance(feature_name, str):
            raise ValueError("Feature evidence contains an invalid feature name.")

        if not isinstance(evidence, Mapping):
            raise ValueError(
                f"Feature evidence for {feature_name} is invalid."
            )

        projected_item = {}

        similarity_score = evidence.get("similarity_score")
        if similarity_score is not None:
            if (
                isinstance(similarity_score, bool)
                or not isinstance(similarity_score, (int, float))
                or not math.isfinite(similarity_score)
                or not 0.0 <= similarity_score <= 1.0
            ):
                raise ValueError(
                    f"Feature evidence for {feature_name} has an invalid score."
                )

            projected_item["similarity_score"] = float(similarity_score)

        status = evidence.get("status")
        if status is not None:
            if not isinstance(status, str):
                raise ValueError(
                    f"Feature evidence for {feature_name} has an invalid status."
                )

            projected_item["status"] = status

        projected_evidence[feature_name] = projected_item

    return projected_evidence


def _build_policy_query(
    question: str,
    report: Mapping,
) -> str:
    """Combine the question with non-sensitive investigation context."""

    context_parts = [
        question,
        f"Duplicate classification: {report.get('classification', 'UNKNOWN')}.",
    ]

    conflicting_features = report.get("conflicting_features", [])
    if isinstance(conflicting_features, (list, tuple)):
        if conflicting_features:
            context_parts.append(
                "Conflicting features: "
                + ", ".join(str(item) for item in conflicting_features)
                + "."
            )

    missing_features = report.get("missing_features", [])
    if isinstance(missing_features, (list, tuple)):
        if missing_features:
            context_parts.append(
                "Missing features: "
                + ", ".join(str(item) for item in missing_features)
                + "."
            )

    return " ".join(context_parts)


def _project_policy_matches(matches: Any) -> list[dict]:
    """
    Convert retrieved policy chunks into JSON-compatible output.

    Retrieved content is preserved, but explicitly labelled as untrusted
    reference material. The label is metadata, not a content filter.
    """

    projected_matches = []

    for match in matches:
        projected_matches.append({
            "chunk_id": match.chunk_id,
            "document_id": match.document_id,
            "document_title": match.document_title,
            "document_type": match.document_type,
            "source_filename": match.source_filename,
            "section_path": match.section_path,
            "score": float(match.score),
            "content_trust": POLICY_CONTENT_TRUST_LABEL,
            "content": match.content,
        })

    return projected_matches


def investigate_review_case(
    review_case_id: int,
    question: str,
    *,
    review_case_getter: Callable | None = None,
    knowledge_retriever: Callable | None = None,
) -> dict:
    """Investigate an existing duplicate review case using policy retrieval.

    This operation is read-only. It does not modify patient records,
    review decisions, identity mappings, or remediation proposals.

    Dependency injection allows tests to replace database and retrieval
    operations without connecting to PostgreSQL, OpenAI, or Pinecone.
    """

    _validate_review_case_id(review_case_id)
    normalized_question = _validate_question(question)

    case_getter = review_case_getter or get_review_case
    retriever = knowledge_retriever or retrieve_knowledge

    review_case = case_getter(review_case_id)

    if not isinstance(review_case, Mapping):
        raise ValueError("The retrieved review case is invalid.")

    report = review_case.get("investigation_report")

    if not isinstance(report, Mapping):
        raise ValueError(
            "The review case does not contain a valid investigation report."
        )

    patient_a = _project_patient_identity(
        report.get("patient_a"),
        "patient_a",
    )
    patient_b = _project_patient_identity(
        report.get("patient_b"),
        "patient_b",
    )

    feature_evidence = _project_feature_evidence(
        report.get("feature_evidence")
    )

    policy_query = _build_policy_query(
        normalized_question,
        report,
    )

    retrieval_response = retriever(
        query=policy_query,
        top_k=DEFAULT_POLICY_TOP_K,
    )

    policy_matches = _project_policy_matches(
        retrieval_response.matches
    )

    return {
        "review_case_id": review_case_id,
        "review_status": review_case.get("review_status"),
        "patient_a": patient_a,
        "patient_b": patient_b,
        "match_score": report.get("match_score"),
        "classification": report.get("classification"),
        "evidence_coverage": report.get("evidence_coverage"),
        "blocking_rules": report.get("blocking_rules", []),
        "feature_evidence": feature_evidence,
        "conflicting_features": report.get("conflicting_features", []),
        "missing_features": report.get("missing_features", []),
        "recommendation": report.get("recommendation"),
        "requires_human_approval": True,
        "policy_retrieval": {
            "query": retrieval_response.query,
            "namespace": retrieval_response.namespace,
            "content_trust": POLICY_CONTENT_TRUST_LABEL,
            "match_count": len(policy_matches),
            "matches": policy_matches,
        },
        "read_only": True,
    }
