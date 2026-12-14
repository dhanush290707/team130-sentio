"""FAISS-backed Retrieval-Augmented Generation (RAG) engine for Sentio.

Uses lightweight TF-IDF embeddings + FAISS IndexFlatIP (cosine similarity)
to stay well within Render memory limits while grounding Nemotron recommendations
in verified synthetic university support resources.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import faiss
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from backend.integrations.nvidia.nemotron_client import generate_grounded_recommendation
from backend.ml.recommendation_safeguards import (
    ACADEMIC_ENGAGEMENT_DEPARTMENTS,
    validate_recommendation_safeguards,
)

KB_PATH = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "knowledge_base"
    / "university_resources.json"
)

_RAG_INDEX_STATE: dict[str, Any] | None = None


def _load_knowledge_base() -> list[dict[str, Any]]:
    if not KB_PATH.exists():
        raise FileNotFoundError(f"Knowledge base not found at {KB_PATH}")
    with KB_PATH.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list) or not data:
        raise ValueError("Knowledge base must be a non-empty JSON list.")
    return data


def _resource_to_text(resource: dict[str, Any]) -> str:
    return (
        f"{resource.get('title', '')}. "
        f"Department: {resource.get('department', '')}. "
        f"Category: {resource.get('category', '')}. "
        f"{resource.get('description', '')} "
        f"Eligibility: {resource.get('eligibility', '')}"
    )


def _get_rag_index() -> dict[str, Any]:
    """Lazy-build and cache the FAISS vector index for the knowledge base."""
    global _RAG_INDEX_STATE
    if _RAG_INDEX_STATE is not None:
        return _RAG_INDEX_STATE

    resources = _load_knowledge_base()
    corpus = [_resource_to_text(r) for r in resources]

    vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
    matrix = vectorizer.fit_transform(corpus).astype(np.float32).toarray()

    # L2-normalize so IndexFlatIP computes cosine similarity
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    embeddings = matrix / norms

    index = faiss.IndexFlatIP(embeddings.shape[1])
    index.add(embeddings)

    _RAG_INDEX_STATE = {
        "resources": resources,
        "vectorizer": vectorizer,
        "index": index,
    }
    return _RAG_INDEX_STATE


def retrieve_support_resources(
    query: str,
    top_k: int = 3,
    min_score: float = 0.05,
) -> list[dict[str, Any]]:
    """Retrieve relevant university support resources using FAISS similarity search.

    Args:
        query: Search query describing student support needs or concerns.
        top_k: Maximum number of resources to return.
        min_score: Minimum cosine similarity score required to include a resource.

    Returns:
        List of matching resource dictionaries with similarity_score and attribution.
    """
    if not isinstance(query, str) or not query.strip():
        return []

    state = _get_rag_index()
    q_vec = state["vectorizer"].transform([query.strip()]).astype(np.float32).toarray()
    norm = np.linalg.norm(q_vec, axis=1, keepdims=True)
    if float(norm[0, 0]) == 0.0:
        return []
    q_vec = q_vec / norm

    k = min(max(1, top_k), len(state["resources"]))
    scores, indices = state["index"].search(q_vec, k)

    results: list[dict[str, Any]] = []
    for score, idx in zip(scores[0], indices[0]):
        if idx < 0 or float(score) < min_score:
            continue
        res = dict(state["resources"][int(idx)])
        res["similarity_score"] = round(float(score), 4)
        results.append(res)
    return results


def _build_query_from_observations(observations: dict[str, Any]) -> str:
    parts: list[str] = []
    for key in ("query", "feedback_text", "requested_assistance_type"):
        val = observations.get(key)
        if isinstance(val, str) and val.strip():
            parts.append(val.strip())

    for list_key in (
        "explicit_concerns",
        "requested_assistance",
        "self_reported_academic_difficulties",
        "supporting_observations",
    ):
        vals = observations.get(list_key)
        if isinstance(vals, list):
            parts.extend(str(v).replace("_", " ") for v in vals if v)

    joined = " ".join(parts).strip()
    # Ensure proactive academic engagement signals retrieve advising/tutoring resources
    # even when no explicit student feedback was submitted.
    if not observations.get("feedback_text") and any(
        kw in joined.lower() for kw in ("lms", "attendance", "assignment", "engagement")
    ):
        joined = f"{joined} academic advising peer mentoring tutoring".strip()
    return joined


def generate_recommendation(
    observations: dict[str, Any],
    top_k: int = 3,
) -> dict[str, Any]:
    """Run full RAG pipeline: retrieve resources via FAISS and ground Nemotron output.

    Args:
        observations: Dictionary of student support observations, concerns, or query.
        top_k: Number of knowledge-base resources to retrieve.

    Returns:
        Grounded recommendation dictionary with recommended_support_action,
        suggested_department, reason_for_recommendation,
        supporting_resource_references, relevant_limitations, and retrieved_resources.
    """
    if not isinstance(observations, dict):
        raise ValueError("observations must be a dictionary.")

    query = _build_query_from_observations(observations)
    if observations.get("engagement_only_observation"):
        candidates = retrieve_support_resources(query, top_k=max(top_k, 5))
        academic_only = [
            r for r in candidates if r.get("department") in ACADEMIC_ENGAGEMENT_DEPARTMENTS
        ]
        retrieved = (academic_only or candidates)[:top_k]
    else:
        retrieved = retrieve_support_resources(query, top_k=top_k)

    rec = generate_grounded_recommendation(observations, retrieved)
    if rec.get("llm_mode") == "nvidia_nim":
        ok, validation_errors = validate_recommendation_safeguards(rec, observations, retrieved)
        if not ok:
            top_resource = retrieved[0] if retrieved else None
            refs = [
                {
                    "resource_id": r["resource_id"],
                    "title": r["title"],
                    "department": r["department"],
                }
                for r in retrieved[:2]
            ]
            rec = {
                "recommended_support_action": (
                    f"Offer voluntary, coordinator-approved outreach to {top_resource['department']} via "
                    f"{top_resource['title']}."
                    if top_resource
                    else "Manual Wellbeing Coordinator review required."
                ),
                "suggested_department": top_resource["department"] if top_resource else "Student Wellbeing",
                "reason_for_recommendation": (
                    f"Matched university resource '{top_resource['title']}' based on observed "
                    "academic/support signals. Note: observations alone do not establish intent or "
                    "underlying cause; alternative non-crisis explanations may apply."
                    if top_resource
                    else "Fallback triggered after semantic validation rejection."
                ),
                "supporting_resource_references": refs,
                "relevant_limitations": (
                    f"{top_resource.get('limitations', 'Advisory recommendation only.')} "
                    "Requires explicit coordinator approval before initiating any outreach."
                    if top_resource
                    else "Requires manual coordinator review."
                ),
                "llm_mode": "fallback_due_to_validation",
                "validation_errors": validation_errors,
            }
    rec["retrieved_resources"] = retrieved
    rec["retrieval_query"] = query
    return rec
