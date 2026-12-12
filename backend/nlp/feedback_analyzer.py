"""Lightweight NLP feedback analysis module for Sentio.

Extracts explicitly expressed concerns, requested assistance, and contextual
sentiment from voluntary synthetic student feedback. Supports optional lazy-loaded
Hugging Face Transformer inference with a Render-compatible lightweight fallback.
"""

from __future__ import annotations

import os
import re
from typing import Any

_HF_PIPELINE: Any = None
_HF_LOAD_ATTEMPTED: bool = False

CONCERN_PATTERNS: dict[str, tuple[str, ...]] = {
    "coursework_or_assignment_difficulty": (
        "falling behind",
        "struggling with",
        "coursework",
        "assignment",
        "problem set",
        "calculus",
        "data structures",
        "econometrics",
        "midterm",
        "deadline",
        "overwhelming",
    ),
    "missed_classes_or_engagement": (
        "missed two lectures",
        "missed lectures",
        "missed class",
        "attendance",
    ),
    "unanswered_or_delayed_support": (
        "haven't heard back",
        "havent heard back",
        "still pending",
        "no response",
        "weeks ago",
        "submitted two requests",
        "submitted three requests",
    ),
    "fragmented_department_navigation": (
        "not sure which office",
        "three different offices",
        "three different departments",
        "don't know where",
        "bounced",
    ),
    "financial_pressure": (
        "financial stress",
        "emergency aid",
        "bursary",
        "rent",
        "affording textbooks",
        "part-time hours",
    ),
    "accessibility_or_accommodations": (
        "accommodation",
        "accommodations",
        "quiet-room",
        "extended time",
    ),
}

ASSISTANCE_PATTERNS: dict[str, tuple[str, ...]] = {
    "Peer Mentoring & Tutoring": ("tutoring", "peer mentoring", "study skills", "study-plan"),
    "Academic Advising": ("extension", "extensions", "advisor", "advising", "academic"),
    "Financial Assistance": ("emergency aid", "bursary", "financial", "textbooks"),
    "Accessibility Services": ("accommodation", "accommodations", "quiet-room"),
    "Student Wellbeing": ("check-in", "overwhelming", "wellbeing", "stress"),
}

_POSITIVE_CUES = (
    "going well",
    "helpful",
    "on track",
    "manageable",
    "resolved",
    "thank you",
    "much clearer",
    "looking forward",
)

_CONCERN_CUES = (
    "falling behind",
    "struggling",
    "worried",
    "overwhelming",
    "stress",
    "haven't heard back",
    "pending",
    "missed",
    "trouble",
    "hard to focus",
)


def preprocess_text(text: str, max_length: int = 2000) -> str:
    """Normalize whitespace, strip control characters, and bound length."""
    if not isinstance(text, str):
        raise ValueError("Feedback text must be a string.")
    cleaned = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", " ", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:max_length]


def _get_hf_sentiment_pipeline() -> tuple[Any, str | None]:
    """Lazy-load Hugging Face sentiment pipeline only when explicitly enabled."""
    global _HF_PIPELINE, _HF_LOAD_ATTEMPTED
    if os.getenv("ENABLE_LOCAL_TRANSFORMER", "false").lower() != "true":
        return None, "ENABLE_LOCAL_TRANSFORMER is not set to 'true' (Render low-memory default)"

    if _HF_LOAD_ATTEMPTED:
        return _HF_PIPELINE, None if _HF_PIPELINE is not None else "Hugging Face pipeline failed to initialize"

    _HF_LOAD_ATTEMPTED = True
    try:
        from transformers import pipeline  # type: ignore

        _HF_PIPELINE = pipeline(
            "sentiment-analysis",
            model="distilbert-base-uncased-finetuned-sst-2-english",
        )
        return _HF_PIPELINE, None
    except Exception as exc:
        _HF_PIPELINE = None
        return None, f"{type(exc).__name__}: {exc}"


def _analyze_sentiment(cleaned_text: str) -> dict[str, Any]:
    """Run contextual sentiment analysis via HF Transformer or lightweight fallback."""
    if not cleaned_text:
        return {
            "label": "NEUTRAL",
            "inference_mode": "lightweight_fallback",
            "fallback_reason": "Empty feedback text",
            "note": "Empty feedback text; no contextual sentiment inferred.",
        }

    hf_pipe, fallback_reason = _get_hf_sentiment_pipeline()
    if hf_pipe is not None:
        try:
            result = hf_pipe(cleaned_text[:512])[0]
            return {
                "label": str(result.get("label", "NEUTRAL")).upper(),
                "inference_mode": "huggingface_transformer",
                "model": "distilbert-base-uncased-finetuned-sst-2-english",
                "note": "Contextual sentiment signal only; not used for psychological profiling.",
            }
        except Exception as exc:
            fallback_reason = f"{type(exc).__name__}: {exc}"

    lowered = cleaned_text.lower()
    pos_hits = sum(1 for cue in _POSITIVE_CUES if cue in lowered)
    neg_hits = sum(1 for cue in _CONCERN_CUES if cue in lowered)

    if neg_hits > pos_hits:
        label = "CONCERN_EXPRESSED"
    elif pos_hits > neg_hits:
        label = "POSITIVE"
    else:
        label = "NEUTRAL"

    return {
        "label": label,
        "inference_mode": "lightweight_fallback",
        "fallback_reason": fallback_reason or "PyTorch/TensorFlow backend unavailable",
        "note": "Contextual sentiment signal only; not used for psychological profiling.",
    }


def analyze_feedback(text: str) -> dict[str, Any]:
    """Analyze voluntary student feedback text for concerns and requested assistance.

    Args:
        text: Raw voluntary student check-in text.

    Returns:
        JSON-compatible dictionary containing cleaned_text, contextual_sentiment,
        explicit_concerns, requested_assistance, and safeguards note.
    """
    cleaned = preprocess_text(text)
    lowered = cleaned.lower()

    explicit_concerns = [
        concern
        for concern, keywords in CONCERN_PATTERNS.items()
        if any(kw in lowered for kw in keywords)
    ]

    requested_assistance = [
        dept
        for dept, keywords in ASSISTANCE_PATTERNS.items()
        if any(kw in lowered for kw in keywords)
    ]

    sentiment = _analyze_sentiment(cleaned)

    return {
        "cleaned_text": cleaned,
        "contextual_sentiment": sentiment,
        "explicit_concerns": explicit_concerns,
        "requested_assistance": requested_assistance,
        "has_explicit_concern_or_request": bool(
            explicit_concerns or requested_assistance
        ),
        "disclaimer": (
            "NLP analysis extracts explicit student-reported concerns and contextual "
            "tone only. It does not perform psychological profiling or clinical diagnosis."
        ),
    }
