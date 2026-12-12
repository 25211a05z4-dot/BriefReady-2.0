"""Analysis orchestrator combining Gemini AI extraction, strict evidence verification,
deterministic accuracy guards, and transparent offline fallback.
"""

from __future__ import annotations

import re
import uuid
from typing import Optional

from app.brief_builder import build_brief_and_checklist, compute_summary
from app.config import Settings, get_settings
from app.gemini_client import GeminiUnavailableError, extract_with_gemini
from app.models import (
    AIExtractionPayload,
    AnalysisMode,
    AnalysisResult,
    AnalyzeRequestInput,
    ClarificationQuestion,
    DecisionItem,
    RequirementItem,
    VaguePhraseItem,
)
from app.offline_engine import extract_offline


def _verify_evidence_substring(raw_request: str, candidate: Optional[str]) -> Optional[str]:
    """Ensure evidence is genuinely present in raw_request (never fabricated).

    Returns the exact substring from raw_request if found, or None if not verifiable.
    """
    if not candidate:
        return None
    cleaned = candidate.strip().strip('"').strip("'")
    if not cleaned:
        return None

    idx = raw_request.lower().find(cleaned.lower())
    if idx != -1:
        return raw_request[idx : idx + len(cleaned)]

    # Normalize internal whitespace for multiline quotes
    norm_raw = re.sub(r"\s+", " ", raw_request)
    norm_cand = re.sub(r"\s+", " ", cleaned)
    if norm_cand.lower() in norm_raw.lower():
        return cleaned

    return None


def _apply_accuracy_guards(
    payload: AIExtractionPayload,
    offline_payload: AIExtractionPayload,
    raw_request: str,
) -> tuple[AIExtractionPayload, list[str]]:
    """Verify evidence quotes and prevent AI omissions on explicit facts (budgets, dates, client duties)."""
    warnings: list[str] = []

    # 1. Verify every requirement's evidence against raw_request
    for req in payload.requirements:
        if req.classification == "Missing":
            req.evidence = None
            continue
        verified = _verify_evidence_substring(raw_request, req.evidence)
        if req.evidence and not verified:
            req.evidence = None
            if req.classification == "Confirmed":
                req.classification = "Unclear"
                req.explanation = (
                    (req.explanation + " ").strip()
                    + "Flagged for review: exact quote could not be verified in the original request."
                )
        else:
            req.evidence = verified

    # 2. Verify every decision's evidence & prevent unconfirmed options from being Selected
    tentative_markers = (
        "maybe",
        "might",
        "could",
        "optionally",
        "still discussing",
        "discussing",
        "deciding between",
        "undecided",
        "not decided",
        "not yet decided",
        "whether ",
        "either ",
        "considering",
        "thinking about",
    )
    for dec in payload.decisions:
        dec.evidence = _verify_evidence_substring(raw_request, dec.evidence)
        if dec.status == "Selected" and dec.evidence:
            ev_low = dec.evidence.lower()
            if any(w in ev_low for w in tentative_markers) or (" or " in ev_low and len(dec.mentioned_options) > 1):
                dec.status = "Suggested"
                dec.selected_option = None
                dec.explanation = "Multiple or tentative options detected; marked Suggested until confirmed."

    # Preserve unresolved/suggested Notification Channel decision if Gemini omitted it
    if not any("notification" in d.topic.lower() for d in payload.decisions):
        for off_dec in offline_payload.decisions:
            if "notification" in off_dec.topic.lower() and off_dec.status in ("Suggested", "Unresolved"):
                payload.decisions.append(off_dec)

    # 3. Merge critical explicit deterministic catches if AI missed them
    existing_names = {r.name.lower() for r in payload.requirements}
    existing_cats = {r.category.lower() for r in payload.requirements}

    for off_req in offline_payload.requirements:
        off_cat = off_req.category.lower()
        if off_cat == "budget" and off_req.evidence:
            budget_reqs = [r for r in payload.requirements if r.category.lower() == "budget"]
            num_match = re.search(r"\d[\d,]*(?:\.\d+)?", off_req.description)
            num_token = num_match.group(0) if num_match else None
            if not budget_reqs:
                payload.requirements.append(off_req)
                warnings.append("Deterministic guard preserved explicit Budget from request.")
            else:
                has_preserved_figure = any(
                    r.classification != "Missing"
                    and (not num_token or num_token in r.description or num_token in (r.evidence or ""))
                    for r in budget_reqs
                )
                if not has_preserved_figure:
                    idx_first = payload.requirements.index(budget_reqs[0])
                    payload.requirements[idx_first] = off_req
                    warnings.append("Deterministic guard preserved stated budget figure and currency from request.")
                elif off_req.classification == "Unclear":
                    for r in budget_reqs:
                        if r.classification == "Confirmed":
                            r.classification = "Unclear"
                            r.explanation = (
                                (r.explanation + " ").strip()
                                + " Approximate budget wording detected; final approved budget remains to be confirmed."
                            )
        elif off_req.classification == "Confirmed" and off_cat in (
            "timeline",
            "client responsibilities",
        ):
            if off_cat not in existing_cats and off_req.name.lower() not in existing_names:
                payload.requirements.append(off_req)
                warnings.append(f"Deterministic guard preserved explicit {off_req.category} from request.")
        elif off_req.classification == "Confirmed" and off_cat == "user roles":
            role_words = [w for w in re.findall(r"[a-zA-Z]{4,}", off_req.name.lower()) if w not in ("user", "role")]
            hay_all = " ".join(f"{r.name} {r.description}".lower() for r in payload.requirements)
            if role_words and not any(w in hay_all for w in role_words):
                payload.requirements.append(off_req)
                warnings.append(f"Deterministic guard preserved user group '{off_req.name}' from request.")

    # Ensure Project Name isn't lost if explicitly present
    if (not payload.project_name or payload.project_name == "To be confirmed") and offline_payload.project_name != "To be confirmed":
        payload.project_name = offline_payload.project_name

    # Ensure vague phrases detected in text are not silently ignored
    existing_vague = {v.phrase.lower() for v in payload.vague_phrases}
    for off_vp in offline_payload.vague_phrases:
        if off_vp.phrase.lower() not in existing_vague:
            payload.vague_phrases.append(off_vp)

    return payload, warnings


def analyze_request(
    payload_input: AnalyzeRequestInput,
    settings: Optional[Settings] = None,
    gemini_client_override: Optional[object] = None,
) -> AnalysisResult:
    """Analyze a raw client request using Gemini AI (when configured) or offline fallback."""
    cfg = settings or get_settings()
    raw_request = payload_input.raw_request
    context = payload_input.context

    offline_payload = extract_offline(raw_request, context)
    mode: AnalysisMode = "offline"
    model_name: Optional[str] = None
    mode_reason = ""
    warnings: list[str] = []

    if payload_input.prefer_offline:
        extraction = offline_payload
        mode = "offline"
        mode_reason = "Offline rules-based analysis selected by user."
    elif not cfg.has_gemini_key and gemini_client_override is None:
        extraction = offline_payload
        mode = "offline"
        mode_reason = (
            "Offline rules-based analysis active (no GEMINI_API_KEY configured on server). "
            "Results are deterministic and do not use generative AI."
        )
    else:
        try:
            ai_payload, used_model = extract_with_gemini(
                raw_request=raw_request,
                context=context,
                settings=cfg,
                client_override=gemini_client_override,
            )
            extraction, guard_warnings = _apply_accuracy_guards(ai_payload, offline_payload, raw_request)
            warnings.extend(guard_warnings)
            mode = "gemini"
            model_name = used_model
            mode_reason = f"Analyzed with Google Gemini ({used_model}) + server-side evidence verification."
        except GeminiUnavailableError as exc:
            extraction = offline_payload
            mode = "offline"
            mode_reason = f"Fallback to offline rules-based analysis: {exc}"
            warnings.append(str(exc))

    # Build typed items with stable IDs
    requirements: list[RequirementItem] = []
    for idx, r in enumerate(extraction.requirements, start=1):
        requirements.append(
            RequirementItem(
                id=f"req-{idx}",
                name=r.name.strip(),
                category=r.category.strip() or "General",
                description=r.description.strip(),
                classification=r.classification,
                evidence=r.evidence,
                explanation=r.explanation.strip(),
                original_classification=r.classification,
            )
        )

    vague_phrases: list[VaguePhraseItem] = []
    for idx, vp in enumerate(extraction.vague_phrases, start=1):
        verified_phrase = _verify_evidence_substring(raw_request, vp.phrase) or vp.phrase.strip()
        vague_phrases.append(
            VaguePhraseItem(
                id=f"vague-{idx}",
                phrase=verified_phrase,
                why_unclear=vp.why_unclear.strip(),
                needs_clarification=vp.needs_clarification.strip(),
                suggested_question=vp.suggested_question.strip(),
            )
        )

    decisions: list[DecisionItem] = []
    for idx, d in enumerate(extraction.decisions, start=1):
        decisions.append(
            DecisionItem(
                id=f"dec-{idx}",
                topic=d.topic.strip(),
                status=d.status,
                selected_option=d.selected_option.strip() if d.selected_option else None,
                mentioned_options=[m.strip() for m in d.mentioned_options if m.strip()],
                evidence=_verify_evidence_substring(raw_request, d.evidence),
                explanation=d.explanation.strip(),
            )
        )

    # Link questions to relevant requirements & decisions
    questions: list[ClarificationQuestion] = []
    for idx, q in enumerate(extraction.questions, start=1):
        qid = f"q-{idx}"
        topic_tokens = [t.lower() for t in q.related_topics] + [
            w for w in re.findall(r"[a-zA-Z]{4,}", q.question.lower())
        ]
        target_req_ids: list[str] = []
        for req in requirements:
            if req.classification in ("Unclear", "Missing"):
                hay = f"{req.name} {req.category} {req.description}".lower()
                if any(tok in hay for tok in topic_tokens):
                    target_req_ids.append(req.id)
                    if not req.related_question_id:
                        req.related_question_id = qid

        target_dec_ids: list[str] = []
        for dec in decisions:
            if dec.status in ("Unresolved", "Suggested"):
                hay = f"{dec.topic} {dec.explanation}".lower()
                if any(tok in hay for tok in topic_tokens):
                    target_dec_ids.append(dec.id)

        questions.append(
            ClarificationQuestion(
                id=qid,
                question=q.question.strip(),
                priority=q.priority,
                why_it_matters=q.why_it_matters.strip(),
                target_requirement_ids=target_req_ids,
                target_decision_ids=target_dec_ids,
            )
        )

    # Sort questions High -> Medium -> Low
    prio_rank = {"High": 0, "Medium": 1, "Low": 2}
    questions.sort(key=lambda item: prio_rank.get(item.priority, 3))

    project_name = extraction.project_name.strip() or (context.project_title or "To be confirmed")
    project_purpose = extraction.project_purpose.strip() or "To be confirmed"

    summary = compute_summary(
        project_name=project_name,
        project_purpose=project_purpose,
        requirements=requirements,
        vague_phrases=vague_phrases,
        decisions=decisions,
    )

    brief_sections, checklist = build_brief_and_checklist(
        project_name=project_name,
        project_purpose=project_purpose,
        target_audience=extraction.target_audience.strip() or "To be confirmed",
        requirements=requirements,
        vague_phrases=vague_phrases,
        decisions=decisions,
        questions=questions,
        context=context,
    )

    return AnalysisResult(
        session_id=str(uuid.uuid4())[:8],
        original_request=raw_request,
        optional_context=context,
        mode=mode,
        model_name=model_name,
        mode_reason=mode_reason,
        summary=summary,
        requirements=requirements,
        vague_phrases=vague_phrases,
        decisions=decisions,
        questions=questions,
        brief_sections=brief_sections,
        checklist=checklist,
        warnings=warnings,
    )
