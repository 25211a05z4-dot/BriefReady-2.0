"""Interactive clarification workflow logic (Feature 8 / Round 3 Improvement 3).

Processes user-provided answers to clarification questions, evaluates whether answers
provide sufficient concrete detail, updates and reclassifies linked requirements/decisions
without overwriting the original client request or original evidence, and regenerates the
brief and deliverables checklist.
"""

from __future__ import annotations

from datetime import datetime, timezone
import re

from app.brief_builder import build_brief_and_checklist, compute_summary
from app.models import AnalysisResult, ClarificationAnswerItem

NON_SUBSTANTIVE_ANSWERS = {
    "idk",
    "i don't know",
    "i dont know",
    "not sure",
    "unsure",
    "tbd",
    "to be decided",
    "to be confirmed",
    "tbc",
    "later",
    "skip",
    "none",
    "n/a",
    "na",
    "maybe",
    "unknown",
    "anything",
    "whatever",
    "no idea",
    "will check",
    "pending",
}


def is_answer_sufficient(answer: str) -> tuple[bool, str]:
    """Evaluate whether a clarification answer provides concrete actionable detail."""
    cleaned = answer.strip()
    if not cleaned:
        return False, "Answer cleared."

    low = re.sub(r"[.!?,]+$", "", cleaned.lower()).strip()
    if low in NON_SUBSTANTIVE_ANSWERS:
        return (
            False,
            f'"{cleaned}" does not confirm a concrete requirement yet. Keep item open until a specific decision is provided.',
        )

    # Very short non-numeric/non-specific acknowledgements like "ok" or "yes"
    if len(low) < 3 and not re.search(r"\d", low):
        return (
            False,
            "Answer is too brief to resolve the requirement. Please provide specific details (e.g., provider name, date, or scope).",
        )

    if low in {"yes", "no", "ok", "okay", "sure", "fine"}:
        return (
            False,
            f'"{cleaned}" is not specific enough on its own. Please state the exact choice or detail.',
        )

    return True, "Clarification recorded and applied to requirement & project brief."


def apply_clarifications(
    analysis: AnalysisResult,
    submitted_answers: list[ClarificationAnswerItem],
) -> AnalysisResult:
    """Apply clarification answers to an AnalysisResult and regenerate brief & checklist."""
    # Deep copy via model_copy/dump so callers stay pure
    updated = analysis.model_copy(deep=True)
    answer_map = {item.question_id: item.answer for item in submitted_answers}
    now_iso = datetime.now(timezone.utc).isoformat()

    req_by_id = {r.id: r for r in updated.requirements}
    dec_by_id = {d.id: d for d in updated.decisions}

    for q in updated.questions:
        if q.id not in answer_map:
            continue
        ans = answer_map[q.id].strip()

        if not ans:
            # User cleared answer -> revert linked items back to their original classification
            q.answer = None
            q.answered_at = None
            q.answer_status = "unanswered"
            q.resolution_note = None
            for rid in q.target_requirement_ids:
                req = req_by_id.get(rid)
                if req and req.clarified_by_user:
                    req.clarified_by_user = False
                    req.clarification_answer = None
                    if req.original_classification:
                        req.classification = req.original_classification
            for did in q.target_decision_ids:
                dec = dec_by_id.get(did)
                if dec and dec.clarified_by_user:
                    dec.clarified_by_user = False
                    dec.selected_option = None
                    dec.status = "Suggested" if dec.mentioned_options else "Unresolved"
            continue

        sufficient, note = is_answer_sufficient(ans)
        q.answer = ans
        q.answered_at = now_iso
        q.resolution_note = note

        if not sufficient:
            q.answer_status = "answered_insufficient"
            # Do NOT silently mark items Confirmed if the answer is vague/insufficient
            for rid in q.target_requirement_ids:
                req = req_by_id.get(rid)
                if req:
                    req.clarification_answer = ans
                    req.clarified_by_user = False
                    if req.original_classification:
                        req.classification = req.original_classification
            continue

        q.answer_status = "answered_sufficient"

        # Update linked requirements while preserving original classification & original evidence
        for rid in q.target_requirement_ids:
            req = req_by_id.get(rid)
            if not req:
                continue
            if req.original_classification is None:
                req.original_classification = req.classification
            req.classification = "Confirmed"
            req.clarified_by_user = True
            req.clarification_answer = ans
            if req.name.lower() == "project name":
                updated.summary.project_name = ans

        # Update linked decisions
        for did in q.target_decision_ids:
            dec = dec_by_id.get(did)
            if not dec:
                continue
            dec.status = "Selected"
            dec.selected_option = ans
            dec.clarified_by_user = True

        # Resolve matching vague phrases if the question addressed them
        q_low = q.question.lower()
        for vp in updated.vague_phrases:
            if f"'{vp.phrase.lower()}'" in q_low or vp.phrase.lower() in q_low:
                vp.resolved = True

    # Recompute summary & regenerate brief/checklist (preserving manual edits & custom tasks)
    updated.summary = compute_summary(
        project_name=updated.summary.project_name,
        project_purpose=updated.summary.project_purpose,
        requirements=updated.requirements,
        vague_phrases=updated.vague_phrases,
        decisions=updated.decisions,
    )

    target_aud = "To be confirmed"
    for req in updated.requirements:
        if req.category.lower() == "target audience":
            target_aud = req.clarification_answer or req.description
            break

    updated.brief_sections, updated.checklist = build_brief_and_checklist(
        project_name=updated.summary.project_name,
        project_purpose=updated.summary.project_purpose,
        target_audience=target_aud,
        requirements=updated.requirements,
        vague_phrases=updated.vague_phrases,
        decisions=updated.decisions,
        questions=updated.questions,
        context=updated.optional_context,
        existing_sections=updated.brief_sections,
        existing_checklist=updated.checklist,
    )
    return updated
