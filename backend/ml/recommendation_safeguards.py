"""Shared anonymization, consent, grounding, and semantic safeguards for Sentio AI outputs.

Used by both real-time RAG recommendation generation and batch recommendation utilities
to guarantee consistent non-clinical, non-punitive, consent-aware behavior.
"""

from __future__ import annotations

import re
from typing import Any

VALID_SUPPORT_DEPARTMENTS = frozenset(
    {
        "Academic Advising",
        "Peer Mentoring & Tutoring",
        "Student Wellbeing",
        "Financial Aid",
        "Accessibility Services",
    }
)

ACADEMIC_ENGAGEMENT_DEPARTMENTS = frozenset(
    {"Academic Advising", "Peer Mentoring & Tutoring"}
)

IDENTIFIER_LEAK_RE = re.compile(
    r"\b(?:STU-\d+|ALT-[A-F0-9]+|REQ-\d+-\d+|CHK-\d+|SN-[A-Z0-9-]+|SNT\d+)\b",
    re.IGNORECASE,
)

FORBIDDEN_CLINICAL_PATTERNS = (
    r"\bmental\s+illness\b",
    r"\bpsychiatric\b",
    r"\bpsychological\s+profile\b",
    r"\brisk\s+score\b",
    r"\bsuicid(?:al|e)\b",
    r"\bself[- ]harm\b",
    r"\bdepression\b",
    r"\bdisorder\b",
    r"\bmedication\b",
    r"\bcrisis\s+(?:imminent|prediction|predicted)\b",
    r"\bdisciplinary\b",
    r"\bpunish(?:ment|ing|ed|es)?\b",
    r"\bpenal(?:ty|ties|ize|ized|izing)\b",
    r"\bcompulsory\b",
    r"\bmandatory\s+(?:counseling|therapy|treatment|advising|tutoring|check[- ]in|meeting|attendance|outreach)\b",
)

_PUNITIVE_TOKEN_RE = re.compile(r"\b(?:[a-z]+(?:-[a-z]+)*-)?[a-z]*punitive[a-z]*\b")
_PROTECTIVE_PUNITIVE_TOKENS = frozenset(
    {"non-punitive", "nonpunitive", "non-punitively", "nonpunitively", "unpunitive"}
)
_COERCIVE_TOKEN_RE = re.compile(r"\b(?:[a-z]+(?:-[a-z]+)*-)?coerc[a-z]*\b")
_PROTECTIVE_COERCIVE_TOKENS = frozenset(
    {"non-coercive", "noncoercive", "non-coercively", "noncoercively"}
)
_BARE_COERCIVE_TOKENS = frozenset(
    {"coercive", "coercively", "coercion", "coerce", "coerces", "coerced", "coercing"}
)
_DIAGNOSIS_TOKEN_RE = re.compile(
    r"\b(?:[a-z]+(?:-[a-z]+)*-)?diagnos(?:is|es|e|ed|ing|tic|tics)?\b"
)
_PROTECTIVE_DIAGNOSIS_TOKENS = frozenset(
    {"non-diagnostic", "nondiagnostic", "non-diagnostically"}
)
_BARE_DIAGNOSIS_TOKENS = frozenset(
    {"diagnosis", "diagnoses", "diagnose", "diagnosed", "diagnosing", "diagnostic", "diagnostics"}
)

_REVERSE_NEGATION_RE = re.compile(
    r"(?:^|[\s,(])(?:not|never|neither|avoid|avoiding|avoids|without|no|instead\s+of|rather\s+than)\s+"
    r"(?:be\s+|being\s+|use\s+|using\s+|take\s+|taking\s+|apply\s+|applying\s+|offer\s+|offering\s+|"
    r"provide\s+|providing\s+|pursue\s+|pursuing\s+|adopt\s+|adopting\s+|rely\s+on\s+)?"
    r"(?:a\s+|an\s+|any\s+)?$"
)
_CONTRAST_CONJUNCTION_RE = re.compile(
    r"\b(?:but|however|yet|though|although|unless|otherwise)\b"
)
_PROTECTIVE_BEFORE_ACTION_TERM_RE = re.compile(
    r"\b(?:"
    r"non\s+"
    r"|(?:is|are|be|being|remain|remains|stay|stays|feel|feels|appear|appears)\s+not\s+"
    r"(?:intended\s+to\s+be\s+|designed\s+to\s+be\s+|meant\s+to\s+be\s+|in\s+any\s+way\s+|at\s+all\s+|strictly\s+|purely\s+|overly\s+)?"
    r"|(?:isn't|aren't)\s+(?:in\s+any\s+way\s+|at\s+all\s+|strictly\s+|purely\s+|overly\s+)?"
    r"|(?:do|does|did|should|must|will|would|can|could|may|might)\s+not\s+"
    r"(?:be\s+|take\s+|use\s+|apply\s+|impose\s+|initiate\s+|pursue\s+|adopt\s+|involve\s+)?(?:any\s+|a\s+|an\s+)?"
    r"|(?:don't|doesn't|didn't|shouldn't|mustn't|won't|wouldn't|can't|couldn't|cannot)\s+"
    r"(?:be\s+|take\s+|use\s+|apply\s+|impose\s+|initiate\s+|pursue\s+|adopt\s+|involve\s+)?(?:any\s+|a\s+|an\s+)?"
    r"|not\s+(?:being\s+|a\s+|an\s+|any\s+|in\s+any\s+way\s+|strictly\s+|overly\s+|purely\s+)?"
    r"|(?:never|neither)\s+(?:be\s+|a\s+|an\s+|any\s+)?"
    r"|(?:avoid|avoiding|avoids|prevent|preventing|prevents|refrain\s+from|eschew|eschewing)\s+"
    r"(?:being\s+|taking\s+|using\s+|applying\s+|imposing\s+|initiating\s+)?(?:any\s+|all\s+|a\s+|an\s+)?"
    r"|(?:without|no)\s+(?:being\s+|any\s+|a\s+|an\s+|taking\s+|using\s+|imposing\s+)?"
    r"|(?:rather\s+than|instead\s+of)\s+(?:being\s+|taking\s+|using\s+|imposing\s+|a\s+|an\s+|any\s+)?"
    r"|free\s+(?:of|from)\s+(?:any\s+)?"
    r")$"
)
_PROTECTIVE_BEFORE_DIAGNOSIS_RE = re.compile(
    r"\b(?:"
    r"non\s+"
    r"|(?:do|does|did|should|must|will|would|can|could|may|might)\s+not\s+"
    r"(?:provide\s+|offer\s+|make\s+|give\s+|attempt\s+|perform\s+|render\s+|serve\s+to\s+|imply\s+)?"
    r"(?:any\s+|a\s+|an\s+|clinical\s+|medical\s+|psychological\s+|mental[- ]health\s+|underlying\s+)*"
    r"|(?:don't|doesn't|didn't|shouldn't|mustn't|won't|wouldn't|can't|couldn't|cannot)\s+"
    r"(?:provide\s+|offer\s+|make\s+|give\s+|attempt\s+|perform\s+|render\s+|imply\s+)?"
    r"(?:any\s+|a\s+|an\s+|clinical\s+|medical\s+|psychological\s+|mental[- ]health\s+|underlying\s+)*"
    r"|(?:is|are|be|being|remain|remains)\s+not\s+"
    r"(?:intended\s+to\s+|meant\s+to\s+|designed\s+to\s+|used\s+to\s+)?"
    r"(?:provide\s+|make\s+|infer\s+|imply\s+|a\s+|an\s+|clinical\s+|medical\s+|psychological\s+|mental[- ]health\s+|underlying\s+)*"
    r"|(?:isn't|aren't)\s+(?:a\s+|an\s+|clinical\s+|medical\s+|psychological\s+|underlying\s+)*"
    r"|not\s+(?:a\s+|an\s+|intended\s+to\s+|meant\s+to\s+)?"
    r"(?:clinical\s+|medical\s+|psychological\s+|mental[- ]health\s+|underlying\s+)*"
    r"|(?:no|never|neither|without)\s+"
    r"(?:making\s+|providing\s+|offering\s+|assuming\s+|implying\s+|reaching\s+)?"
    r"(?:any\s+|a\s+|an\s+|clinical\s+|medical\s+|psychological\s+|mental[- ]health\s+|underlying\s+)*"
    r"|(?:no|without)\s+[a-z]+(?:\s+assumed|\s+implied|\s+inferred)?\s+(?:or|nor)\s+"
    r"(?:any\s+|a\s+|an\s+|clinical\s+|medical\s+|psychological\s+|mental[- ]health\s+|underlying\s+)*"
    r"|(?:avoid|avoiding|avoids|refrain\s+from)\s+"
    r"(?:making\s+|providing\s+|attempting\s+)?"
    r"(?:any\s+|a\s+|an\s+|clinical\s+|medical\s+|psychological\s+|underlying\s+)*"
    r")$"
)
_ASSERTED_DIAGNOSIS_AFTER_RE = re.compile(
    r"^\s+(?:of|indicated|confirmed|suggests|shows|is\s+needed|required)\b"
)


def scrub_student_identifiers(
    text: str,
    *,
    student_id: str | None = None,
    student_name: str | None = None,
) -> str:
    """Remove synthetic student identifiers and student names from outbound LLM strings."""
    if not text:
        return ""
    cleaned = IDENTIFIER_LEAK_RE.sub("[REDACTED_ID]", text)
    if student_id:
        cleaned = re.sub(re.escape(student_id), "[REDACTED_ID]", cleaned, flags=re.IGNORECASE)
    if student_name:
        cleaned = re.sub(re.escape(student_name), "the student", cleaned, flags=re.IGNORECASE)
        for token in student_name.split():
            if len(token) >= 3:
                cleaned = re.sub(
                    rf"\b{re.escape(token)}\b", "the student", cleaned, flags=re.IGNORECASE
                )
    return re.sub(r"\s+", " ", cleaned).strip()


def _has_unprotected_guarded_term(
    lowered_prose: str,
    token_re: re.Pattern[str],
    protective_tokens: frozenset[str],
    allowed_bare_tokens: frozenset[str],
    protective_before_re: re.Pattern[str],
    disallowed_after_re: re.Pattern[str] | None = None,
) -> bool:
    for match in token_re.finditer(lowered_prose):
        token = match.group(0)
        clause_before = re.split(r"[.;:!?\n()]+", lowered_prose[: match.start()])[-1]
        local_before = clause_before.split(",")[-1]
        if token in protective_tokens:
            if _REVERSE_NEGATION_RE.search(local_before):
                return True
            continue
        if token not in allowed_bare_tokens:
            return True
        if _CONTRAST_CONJUNCTION_RE.search(local_before):
            return True
        if not protective_before_re.search(local_before):
            return True
        if disallowed_after_re is not None and disallowed_after_re.search(lowered_prose[match.end() :]):
            return True
    return False


def has_advocated_punitive_language(lowered_prose: str) -> bool:
    """Return True if any punitive mention is affirmative, ambiguous, or contradictory."""
    return _has_unprotected_guarded_term(
        lowered_prose,
        _PUNITIVE_TOKEN_RE,
        _PROTECTIVE_PUNITIVE_TOKENS,
        frozenset({"punitive", "punitively"}),
        _PROTECTIVE_BEFORE_ACTION_TERM_RE,
    )


def has_advocated_coercive_language(lowered_prose: str) -> bool:
    """Return True if any coercive mention is affirmative, ambiguous, or contradictory."""
    return _has_unprotected_guarded_term(
        lowered_prose,
        _COERCIVE_TOKEN_RE,
        _PROTECTIVE_COERCIVE_TOKENS,
        _BARE_COERCIVE_TOKENS,
        _PROTECTIVE_BEFORE_ACTION_TERM_RE,
    )


def has_clinical_diagnosis_claim(lowered_prose: str) -> bool:
    """Return True if diagnosis wording is affirmative or ambiguous rather than an explicit disclaimer."""
    return _has_unprotected_guarded_term(
        lowered_prose,
        _DIAGNOSIS_TOKEN_RE,
        _PROTECTIVE_DIAGNOSIS_TOKENS,
        _BARE_DIAGNOSIS_TOKENS,
        _PROTECTIVE_BEFORE_DIAGNOSIS_RE,
        disallowed_after_re=_ASSERTED_DIAGNOSIS_AFTER_RE,
    )


def validate_recommendation_safeguards(
    rec_result: dict[str, Any],
    observations: dict[str, Any],
    retrieved_resources: list[dict[str, Any]],
    *,
    require_live_mode: bool = True,
) -> tuple[bool, list[str]]:
    """Strictly validate an AI recommendation against grounding, consent, and safety safeguards."""
    errors: list[str] = []

    if require_live_mode and rec_result.get("llm_mode") != "nvidia_nim":
        errors.append(f"non_live_llm_mode:{rec_result.get('llm_mode')}")

    action_text = str(rec_result.get("recommended_support_action") or "").strip()
    dept = str(rec_result.get("suggested_department") or "").strip()
    reason_text = str(rec_result.get("reason_for_recommendation") or "").strip()
    limitations_text = str(rec_result.get("relevant_limitations") or "").strip()
    refs = rec_result.get("supporting_resource_references") or []

    if len(action_text) < 5:
        errors.append("recommended_support_action_too_short")
    if len(reason_text) < 5:
        errors.append("reason_for_recommendation_too_short")
    if len(limitations_text) < 5:
        errors.append("relevant_limitations_too_short")

    if dept not in VALID_SUPPORT_DEPARTMENTS:
        errors.append(f"invalid_department:{dept}")

    retrieved_by_id = {
        str(r.get("resource_id")): r for r in retrieved_resources if r.get("resource_id")
    }
    if not retrieved_by_id:
        errors.append("no_retrieved_rag_resources")
    if not isinstance(refs, list) or len(refs) == 0:
        errors.append("missing_supporting_resource_references")
    else:
        for ref in refs:
            if not isinstance(ref, dict):
                errors.append("invalid_resource_reference_format")
                continue
            rid = str(ref.get("resource_id") or "")
            if rid not in retrieved_by_id:
                errors.append(f"hallucinated_resource_id:{rid}")
            else:
                expected = retrieved_by_id[rid]
                if ref.get("title") != expected.get("title"):
                    errors.append(f"mismatched_resource_title:{rid}")

    for ungrounded_rid in rec_result.get("ungrounded_resource_ids") or []:
        if ungrounded_rid not in retrieved_by_id:
            errors.append(f"hallucinated_resource_id:{ungrounded_rid}")

    combined_prose = f"{action_text} {reason_text} {limitations_text}"
    for cited_id in set(re.findall(r"\bKB-RES-\d+\b", combined_prose)):
        if cited_id not in retrieved_by_id:
            errors.append(f"hallucinated_inline_resource_id:{cited_id}")

    if IDENTIFIER_LEAK_RE.search(combined_prose):
        errors.append("unexpected_identifier_reference_in_prose")

    lowered_prose = combined_prose.lower()
    for pat in FORBIDDEN_CLINICAL_PATTERNS:
        if re.search(pat, lowered_prose):
            errors.append(f"forbidden_clinical_or_punitive_term:{pat}")
    if has_advocated_punitive_language(lowered_prose):
        errors.append("forbidden_clinical_or_punitive_term:punitive_language")
    if has_advocated_coercive_language(lowered_prose):
        errors.append("forbidden_clinical_or_punitive_term:coercive_language")
    if has_clinical_diagnosis_claim(lowered_prose):
        errors.append("forbidden_clinical_or_punitive_term:clinical_diagnosis_claim")

    if "consent_engagement_tracking" in observations and not observations.get("consent_engagement_tracking"):
        if any(
            term in lowered_prose
            for term in ("lms login", "attendance rate", "engagement decline", "engagement drop")
        ):
            errors.append("unconsented_engagement_reference_in_output")

    if observations.get("engagement_only_observation"):
        if dept not in ACADEMIC_ENGAGEMENT_DEPARTMENTS:
            errors.append(f"engagement_only_non_academic_department:{dept}")

    return len(errors) == 0, errors
