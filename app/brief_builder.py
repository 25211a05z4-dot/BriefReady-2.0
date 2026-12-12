"""Generates the 16-section structured project brief and interactive deliverables checklist."""

from __future__ import annotations

from typing import Optional

from app.models import (
    AnalysisSummary,
    BriefSection,
    BriefSectionStatus,
    ChecklistItem,
    ClarificationQuestion,
    DecisionItem,
    ProjectContextInput,
    RequirementItem,
    VaguePhraseItem,
)

TBC = "To be confirmed"


def compute_summary(
    project_name: str,
    project_purpose: str,
    requirements: list[RequirementItem],
    vague_phrases: list[VaguePhraseItem],
    decisions: list[DecisionItem],
) -> AnalysisSummary:
    """Compute requirement counts and clarity score (0-100)."""
    confirmed = sum(1 for r in requirements if r.classification == "Confirmed")
    unclear = sum(1 for r in requirements if r.classification == "Unclear")
    missing = sum(1 for r in requirements if r.classification == "Missing")
    unresolved_dec = sum(1 for d in decisions if d.status != "Selected")
    unresolved_vague = sum(1 for v in vague_phrases if not v.resolved)

    total_reqs = max(len(requirements), 1)
    # Clarity reflects confirmed ratio penalized lightly by unresolved decisions & vague items
    base_ratio = (confirmed + 0.35 * unclear) / total_reqs
    penalty = min(0.25, 0.03 * unresolved_dec + 0.02 * unresolved_vague)
    score = int(round(max(5, min(100, (base_ratio - penalty) * 100))))

    return AnalysisSummary(
        project_name=project_name or TBC,
        project_purpose=project_purpose or TBC,
        confirmed_count=confirmed,
        unclear_count=unclear,
        missing_count=missing,
        vague_count=unresolved_vague,
        unresolved_decisions_count=unresolved_dec,
        clarity_score=score,
    )


def _format_req_line(req: RequirementItem) -> str:
    if req.clarified_by_user and req.clarification_answer:
        base = f"- **{req.name}**: [User Clarification] {req.clarification_answer}"
        if req.evidence:
            base += f' (Original wording: "{req.evidence}")'
        return base
    if req.classification == "Confirmed":
        return f"- **{req.name}**: {req.description}"
    if req.classification == "Unclear":
        return f"- **{req.name}** *(Needs clarification)*: {req.description}"
    return f"- **{req.name}**: {TBC}"


def _build_section(
    sec_id: str,
    title: str,
    matched_reqs: list[RequirementItem],
    fallback_text: str = TBC,
    extra_lines: Optional[list[str]] = None,
) -> BriefSection:
    lines: list[str] = []
    tags: set[str] = set()
    confirmed_items = [r for r in matched_reqs if r.classification == "Confirmed"]
    unclear_items = [r for r in matched_reqs if r.classification == "Unclear"]
    missing_items = [r for r in matched_reqs if r.classification == "Missing"]

    for r in confirmed_items:
        lines.append(_format_req_line(r))
        tags.add("User Clarification" if r.clarified_by_user else "Original Request")

    for r in unclear_items:
        lines.append(_format_req_line(r))
        tags.add("Needs Clarification")

    if extra_lines:
        lines.extend(extra_lines)

    if not lines:
        if fallback_text != TBC:
            lines.append(fallback_text)
            tags.add("Original Request")
        else:
            for r in missing_items:
                lines.append(f"- **{r.name}**: {TBC} — {r.description}")
            if not lines:
                lines.append(TBC)
            tags.add("To be confirmed")

    status: BriefSectionStatus
    if confirmed_items and not unclear_items and not missing_items:
        status = "Clarified" if any(r.clarified_by_user for r in confirmed_items) else "Confirmed"
    elif confirmed_items or (fallback_text != TBC and not missing_items):
        status = "Clarified" if any(r.clarified_by_user for r in confirmed_items) else "Partially Confirmed"
    else:
        status = "To be confirmed"

    return BriefSection(
        id=sec_id,
        title=title,
        content="\n".join(lines),
        status=status,
        source_tags=sorted(tags),
    )


def build_brief_and_checklist(
    project_name: str,
    project_purpose: str,
    target_audience: str,
    requirements: list[RequirementItem],
    vague_phrases: list[VaguePhraseItem],
    decisions: list[DecisionItem],
    questions: list[ClarificationQuestion],
    context: Optional[ProjectContextInput] = None,
    existing_sections: Optional[list[BriefSection]] = None,
    existing_checklist: Optional[list[ChecklistItem]] = None,
) -> tuple[list[BriefSection], list[ChecklistItem]]:
    """Build all 16 brief sections and the interactive deliverable checklist."""

    def by_cats(*cats: str) -> list[RequirementItem]:
        low_cats = {c.lower() for c in cats}
        return [r for r in requirements if r.category.lower() in low_cats]

    # 1. Project Overview
    overview_lines = [f"- **Project Name**: {project_name or TBC}"]
    if context and context.client_name:
        overview_lines.append(f"- **Client**: {context.client_name} *(from optional context)*")
    if context and context.project_type:
        overview_lines.append(f"- **Project Type**: {context.project_type} *(from optional context)*")
    overview_reqs = by_cats("Project Overview")
    for r in overview_reqs:
        if r.name.lower() != "project name":
            overview_lines.append(_format_req_line(r))
    overview_status: BriefSectionStatus = (
        "Confirmed" if project_name != TBC and project_purpose != TBC else "Partially Confirmed"
    )
    overview_tags = ["Original Request"]
    if any(r.clarified_by_user for r in overview_reqs):
        overview_tags.append("User Clarification")
        overview_status = "Clarified"
    sec_1 = BriefSection(
        id="sec-overview",
        title="1. Project Overview",
        content="\n".join(overview_lines),
        status=overview_status,
        source_tags=overview_tags,
    )

    # 2. Project Objectives
    sec_2 = _build_section(
        "sec-objectives",
        "2. Project Objectives",
        [r for r in overview_reqs if "purpose" in r.name.lower() or "objective" in r.name.lower()],
        fallback_text=project_purpose if project_purpose != TBC else TBC,
    )

    # 3. Target Audience
    aud_reqs = by_cats("Target Audience")
    sec_3 = _build_section(
        "sec-audience",
        "3. Target Audience",
        aud_reqs,
        fallback_text=target_audience if target_audience != TBC else TBC,
    )

    # 4. Project Scope
    confirmed_scope = [
        r for r in requirements
        if r.classification == "Confirmed"
        and r.category.lower() in ("pages & screens", "functional features", "integrations", "workflows")
    ]
    unclear_scope = [
        r for r in requirements
        if r.classification == "Unclear"
        and r.category.lower() in ("pages & screens", "functional features", "integrations", "workflows")
    ]
    scope_lines: list[str] = []
    if confirmed_scope:
        scope_lines.append("**In Scope (Confirmed):**")
        scope_lines.extend(_format_req_line(r) for r in confirmed_scope)
    if unclear_scope:
        scope_lines.append("\n**Pending Scope Confirmation:**")
        scope_lines.extend(_format_req_line(r) for r in unclear_scope)
    if not scope_lines:
        scope_lines.append(TBC)
    sec_4 = BriefSection(
        id="sec-scope",
        title="4. Project Scope",
        content="\n".join(scope_lines),
        status="Partially Confirmed" if (confirmed_scope and unclear_scope) else ("Confirmed" if confirmed_scope else "To be confirmed"),
        source_tags=["Original Request"] if confirmed_scope else ["To be confirmed"],
    )

    # 5-9
    sec_5 = _build_section("sec-pages", "5. Pages and Screens", by_cats("Pages & Screens"))
    sec_6 = _build_section(
        "sec-functional",
        "6. Functional Requirements",
        by_cats("Functional Features", "User Roles", "Workflows"),
    )
    sec_7 = _build_section("sec-design", "7. Design Requirements", by_cats("Design"))
    sec_8 = _build_section("sec-technical", "8. Technical Requirements", by_cats("Technical"))
    sec_9 = _build_section("sec-integrations", "9. Integrations", by_cats("Integrations"))

    # 10. Deliverables
    deliv_reqs = by_cats("Deliverables", "Developer Responsibilities")
    deliv_lines = [_format_req_line(r) for r in deliv_reqs]
    if not deliv_lines:
        for r in requirements:
            if r.classification == "Confirmed" and r.category.lower() in ("pages & screens", "functional features", "integrations"):
                deliv_lines.append(f"- Deliver **{r.name}** ({r.category})")
    sec_10 = BriefSection(
        id="sec-deliverables",
        title="10. Deliverables",
        content="\n".join(deliv_lines) if deliv_lines else TBC,
        status="Confirmed" if deliv_lines else "To be confirmed",
        source_tags=["Original Request"] if deliv_lines else ["To be confirmed"],
    )

    # 11-12
    sec_11 = _build_section("sec-timeline", "11. Timeline and Deadlines", by_cats("Timeline"))
    sec_12 = _build_section("sec-budget", "12. Budget", by_cats("Budget"))

    # 13. Responsibilities
    client_reqs = by_cats("Client Responsibilities", "Client Materials")
    dev_reqs = by_cats("Developer Responsibilities")
    resp_lines: list[str] = []
    if client_reqs:
        resp_lines.append("**Client Responsibilities:**")
        resp_lines.extend(_format_req_line(r) for r in client_reqs)
    else:
        resp_lines.append(f"**Client Responsibilities:** {TBC}")
    if dev_reqs:
        resp_lines.append("\n**Developer Responsibilities:**")
        resp_lines.extend(_format_req_line(r) for r in dev_reqs)
    else:
        resp_lines.append("\n**Developer Responsibilities:** Design, build, and deliver confirmed scope items.")
    sec_13 = BriefSection(
        id="sec-responsibilities",
        title="13. Responsibilities",
        content="\n".join(resp_lines),
        status="Confirmed" if any(r.classification == "Confirmed" for r in client_reqs) else "Partially Confirmed",
        source_tags=["Original Request"] if client_reqs else ["To be confirmed"],
    )

    # 14. Constraints and Dependencies
    constraint_reqs = by_cats("Constraints")
    dec_lines: list[str] = []
    for d in decisions:
        if d.status == "Selected":
            dec_lines.append(f"- **{d.topic}**: {d.selected_option} *(Selected)*")
        elif d.status == "Suggested":
            opts = ", ".join(d.mentioned_options) if d.mentioned_options else TBC
            dec_lines.append(f"- **{d.topic}**: {TBC} *(Mentioned options: {opts} — not yet selected)*")
        else:
            dec_lines.append(f"- **{d.topic}**: {TBC} — {d.explanation}")
    sec_14 = _build_section(
        "sec-constraints",
        "14. Constraints and Dependencies",
        constraint_reqs,
        extra_lines=dec_lines if dec_lines else None,
    )

    # 15. Acceptance Criteria
    sec_15 = _build_section("sec-acceptance", "15. Acceptance Criteria", by_cats("Acceptance Criteria"))

    # 16. Pending Clarifications
    pending_lines: list[str] = []
    for q in questions:
        if q.answer_status == "answered_sufficient" and q.answer:
            pending_lines.append(f"- **[Resolved via Q&A]** {q.question} -> *Answer:* {q.answer}")
        else:
            pending_lines.append(f"- **[{q.priority}]** {q.question}")
    for vp in vague_phrases:
        if not vp.resolved:
            pending_lines.append(f"- **Vague term '{vp.phrase}'**: {vp.needs_clarification}")
    sec_16 = BriefSection(
        id="sec-pending",
        title="16. Pending Clarifications",
        content="\n".join(pending_lines) if pending_lines else "No open clarifications remaining.",
        status="Confirmed" if not any(q.answer_status != "answered_sufficient" for q in questions) else "To be confirmed",
        source_tags=["To be confirmed"] if pending_lines else ["User Clarification"],
    )

    sections = [
        sec_1, sec_2, sec_3, sec_4, sec_5, sec_6, sec_7, sec_8,
        sec_9, sec_10, sec_11, sec_12, sec_13, sec_14, sec_15, sec_16,
    ]

    # Preserve manual user edits if sections were explicitly edited before regeneration
    if existing_sections:
        edited_map = {s.id: s for s in existing_sections if s.is_edited}
        for idx, sec in enumerate(sections):
            if sec.id in edited_map:
                sections[idx] = edited_map[sec.id]

    # Build interactive deliverables checklist (never turning speculative items into confirmed!)
    existing_done = {c.title.lower(): c.completed for c in (existing_checklist or [])}
    checklist: list[ChecklistItem] = []
    seen_titles: set[str] = set()

    def add_check(title: str, status: str, req_name: Optional[str], notes: str = "") -> None:
        key = title.lower()
        if key in seen_titles:
            return
        seen_titles.add(key)
        checklist.append(
            ChecklistItem(
                id=f"chk-{len(checklist) + 1}",
                title=title,
                status=status,  # type: ignore[arg-type]
                completed=existing_done.get(key, False),
                related_requirement=req_name,
                notes=notes,
            )
        )

    for req in requirements:
        if req.classification == "Confirmed":
            if req.category.lower() in ("pages & screens", "functional features", "integrations", "workflows", "design", "technical", "deliverables"):
                status = "Clarified" if req.clarified_by_user else "Confirmed"
                note = f"User clarification: {req.clarification_answer}" if req.clarified_by_user else (f'Evidence: "{req.evidence}"' if req.evidence else "")
                add_check(f"Implement {req.name}", status, req.name, note)
            elif req.category.lower() == "client responsibilities":
                add_check(f"Collect client deliverable: {req.name}", "Confirmed", req.name, req.description)
        else:
            add_check(f"Confirm {req.name} with client", "Pending Confirmation", req.name, req.description)

    for dec in decisions:
        if dec.status != "Selected":
            add_check(f"Finalize decision: {dec.topic}", "Pending Confirmation", dec.topic, dec.explanation)

    # Keep any user-added custom checklist items
    if existing_checklist:
        for custom in existing_checklist:
            if custom.is_custom and custom.title.lower() not in seen_titles:
                checklist.append(custom)

    return sections, checklist
