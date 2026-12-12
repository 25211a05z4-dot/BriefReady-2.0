"""Lightweight deterministic rules-based offline extraction engine.

Provides full BriefReady 2.0 functionality when no Gemini API key is configured
or when the AI provider is unavailable. Never fabricates evidence or turns
suggestions into confirmed requirements.
"""

from __future__ import annotations

import re
from typing import Optional

from app.models import (
    AIExtractedDecision,
    AIExtractedQuestion,
    AIExtractedRequirement,
    AIExtractedVaguePhrase,
    AIExtractionPayload,
    ProjectContextInput,
)

# Phrases indicating uncertainty or suggestion rather than firm commitment
UNCERTAINTY_MARKERS = (
    "maybe",
    "might",
    "could",
    "possibly",
    "perhaps",
    "optionally",
    "optional",
    "nice to have",
    "consider",
    "thinking about",
    "not sure",
    "probably",
    "ideally",
    "either ",
    "or similar",
)

# Dictionary of vague/subjective words with guidance
VAGUE_TERM_CATALOG: list[tuple[str, str, str, str]] = [
    (
        "modern",
        "Subjective visual style with no concrete layout, typography, or reference examples.",
        "Visual style preferences, reference websites, or brand guidelines.",
        "What does 'modern' mean visually for this project—do you have 2–3 reference sites or brand guidelines you like?",
    ),
    (
        "simple",
        "Does not define scope boundaries, number of screens, or complexity limits.",
        "Exact number of screens, core flows, and features considered essential vs out-of-scope.",
        "When you say 'simple', which exact steps or features are essential for launch, and what should stay out of scope?",
    ),
    (
        "minimal",
        "Subjective aesthetic term that does not specify layout density, whitespace, or content blocks.",
        "Sample layouts or clarity on what content belongs on each screen.",
        "Do you have reference examples for the 'minimal' look, and what content blocks should appear on the main pages?",
    ),
    (
        "user-friendly",
        "General usability goal without measurable UX criteria or target user workflow constraints.",
        "Key user journeys, accessibility needs, and onboarding expectations.",
        "Which user tasks must feel effortless first, and are there specific accessibility or onboarding standards to meet?",
    ),
    (
        "user friendly",
        "General usability goal without measurable UX criteria or target user workflow constraints.",
        "Key user journeys and accessibility expectations.",
        "Which user tasks must feel effortless first, and are there specific accessibility requirements?",
    ),
    (
        "attractive",
        "Subjective visual expectation without concrete design references or brand assets.",
        "Brand colors, imagery style, and design inspirations.",
        "What visual references or brand assets define an 'attractive' look for your audience?",
    ),
    (
        "fast",
        "Performance expectation with no measurable response-time or Core Web Vitals target.",
        "Expected page load time, traffic volume, or performance benchmarks.",
        "Are there specific speed targets (e.g., sub-2s page loads) or expected concurrent user counts?",
    ),
    (
        "quickly",
        "Ambiguous timeline expression with no calendar date or milestone schedule.",
        "Target launch date and intermediate review milestones.",
        "What exact calendar deadline or launch window do you mean by 'quickly'?",
    ),
    (
        "asap",
        "Urgency indicator that does not establish a firm delivery date or priority order.",
        "Exact target delivery date and minimum viable launch scope.",
        "What is the exact target date for 'ASAP', and can features be phased if needed?",
    ),
    (
        "soon",
        "Unbounded timeframe that prevents realistic scheduling.",
        "Target week or calendar date for delivery.",
        "What specific target date or week are you aiming for?",
    ),
    (
        "secure",
        "Broad security goal without specifying authentication, compliance, or data protection rules.",
        "Required auth method, encryption/compliance rules (e.g., GDPR), and user roles.",
        "What specific security requirements apply (e.g., login method, role permissions, data compliance)?",
    ),
    (
        "professional",
        "Subjective tone/visual quality without concrete brand or copy guidelines.",
        "Brand tone, visual examples, and who provides final copy/media.",
        "Can you share examples of competitors or sites whose 'professional' style matches what you expect?",
    ),
    (
        "advanced",
        "Open-ended scope word that could hide complex workflows or integrations.",
        "Specific capabilities expected rather than generic 'advanced' functionality.",
        "Which exact capabilities do you consider 'advanced' so we can scope them accurately?",
    ),
    (
        "easy to use",
        "Subjective usability expectation without concrete workflow or device benchmarks.",
        "Primary user personas and their technical familiarity.",
        "Who are the primary users, and which workflow should be optimized for simplicity?",
    ),
    (
        "intuitive",
        "Subjective UX goal lacking concrete navigation or interaction rules.",
        "Navigation structure and any reference apps users already know.",
        "Are there existing tools your users already find intuitive that we should align with?",
    ),
    (
        "clean",
        "Subjective visual preference without concrete layout or typography specifications.",
        "Layout density preferences and visual references.",
        "Could you share 1–2 examples of the 'clean' layout style you have in mind?",
    ),
    (
        "scalable",
        "Architecture claim without expected user/data volume numbers.",
        "Expected traffic, storage growth, and future expansion plans.",
        "What expected user volume or data growth should the system be sized to handle in year one?",
    ),
]

NAME_STOP_WORDS = {
    "a", "an", "the", "new", "modern", "simple", "online", "web", "app", "website",
    "application", "platform", "portal", "store", "shop", "system", "site", "project",
    "mobile", "build", "create", "develop", "for", "with", "that", "which",
}

KNOWN_TECH_OPTIONS = {
    "payment": ["stripe", "razorpay", "paypal", "paytm", "phonepe", "upi", "square", "cashfree", "braintree"],
    "crm": ["salesforce", "hubspot", "zoho", "pipedrive", "freshsales", "airtable"],
    "auth": ["oauth", "google login", "sso", "jwt", "firebase auth", "auth0", "email/password", "otp", "magic link"],
    "hosting": ["aws", "vercel", "netlify", "render", "heroku", "azure", "gcp", "google cloud", "digitalocean", "cloudflare", "railway"],
    "stack": ["react", "next.js", "nextjs", "vue", "angular", "streamlit", "django", "fastapi", "flask", "node", "wordpress", "shopify", "woocommerce"],
}


def _split_sentences(text: str) -> list[str]:
    """Split text into sentences preserving original substrings."""
    parts = re.split(r"(?<=[.!?])\s+|\n+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def _has_uncertainty(text: str) -> bool:
    low = f" {text.lower()} "
    return any(marker in low for marker in UNCERTAINTY_MARKERS)


def _find_sentence_for_match(sentences: list[str], span_text: str) -> str:
    low_span = span_text.lower()
    for sent in sentences:
        if low_span in sent.lower():
            return sent
    return span_text


def _extract_project_name(raw_request: str, context: ProjectContextInput) -> tuple[str, Optional[str]]:
    patterns = [
        r'(?:called|named|titled)\s+["\']?([A-Z][A-Za-z0-9&\-\' ]{1,45}?)(?=["\']?(?:[.,;!\n]|$|\s+(?:and|which|that|for|with|to)\b))',
        r'(?:project\s+name\s*[:\-]\s*)["\']?([A-Za-z0-9&\-\' ]{2,45}?)(?=["\']?(?:[.,;!\n]|$))',
    ]
    for pat in patterns:
        m = re.search(pat, raw_request)
        if m:
            candidate = m.group(1).strip(" .,'\"")
            if candidate and candidate.lower() not in NAME_STOP_WORDS:
                return candidate, m.group(0).strip()

    if context.project_title:
        return context.project_title, None

    return "To be confirmed", None


def _extract_budget(raw_request: str, sentences: list[str]) -> Optional[tuple[str, str, bool]]:
    """Return (formatted_budget, evidence, is_unclear) or None."""
    # Match currency symbols or codes with numbers (preserving exact formatting)
    patterns = [
        r"(?:₹|Rs\.?|INR)\s?\d[\d,]*(?:\.\d+)?(?:\s?[kKlLmM]|\s?(?:lakhs?|crores?|thousand|million))?",
        r"(?:\$|USD)\s?\d[\d,]*(?:\.\d+)?(?:\s?[kKmM]|\s?(?:thousand|million))?",
        r"(?:€|EUR|£|GBP)\s?\d[\d,]*(?:\.\d+)?(?:\s?[kKmM])?",
        r"\d[\d,]*(?:\.\d+)?\s?(?:INR|USD|EUR|GBP|Rs\.?|rupees|dollars)\b",
    ]
    for pat in patterns:
        m = re.search(pat, raw_request, flags=re.IGNORECASE)
        if m:
            val = m.group(0).strip()
            ev = _find_sentence_for_match(sentences, val)
            unclear = any(w in ev.lower() for w in ("around", "approx", "approximately", "roughly", "maybe", "flexible"))
            return val, ev, unclear

    vague_budget = re.search(
        r"\b(low budget|tight budget|affordable|cheap|flexible budget|budget TBD|to be discussed)\b",
        raw_request,
        flags=re.IGNORECASE,
    )
    if vague_budget:
        ev = _find_sentence_for_match(sentences, vague_budget.group(0))
        return vague_budget.group(0), ev, True
    return None


def _extract_deadline(raw_request: str, sentences: list[str]) -> Optional[tuple[str, str, bool]]:
    """Return (deadline_str, evidence, is_unclear) or None."""
    months = (
        r"January|February|March|April|May|June|July|August|September|October|November|December|"
        r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec"
    )
    date_patterns = [
        rf"\b(?:{months})\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}\b",
        rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{months}),?\s+\d{{4}}\b",
        r"\b\d{4}-\d{2}-\d{2}\b",
        r"\b\d{1,2}/\d{1,2}/\d{2,4}\b",
        rf"\b(?:by|before|in)\s+(?:{months})\s+\d{{4}}\b",
        r"\b(?:within|in)\s+\d+\s+(?:days?|weeks?|months?)\b",
    ]
    for pat in date_patterns:
        m = re.search(pat, raw_request, flags=re.IGNORECASE)
        if m:
            val = m.group(0).strip()
            ev = _find_sentence_for_match(sentences, val)
            return val, ev, False

    vague_time = re.search(r"\b(ASAP|as soon as possible|quickly|urgently|urgent|soon)\b", raw_request, flags=re.IGNORECASE)
    if vague_time:
        ev = _find_sentence_for_match(sentences, vague_time.group(0))
        return vague_time.group(0), ev, True
    return None


def _extract_pages(raw_request: str, sentences: list[str]) -> Optional[tuple[list[str], str, bool]]:
    m = re.search(
        r"(?:should\s+have|include|with|need|pages?\s*(?:are|:))\s+([A-Za-z0-9 ,&/\-]+?)\s+pages?\b",
        raw_request,
        flags=re.IGNORECASE,
    )
    if m:
        raw_list = m.group(1)
        items = [p.strip(" .") for p in re.split(r",|\band\b", raw_list) if p.strip(" .")]
        if items:
            ev = _find_sentence_for_match(sentences, m.group(0))
            return items, ev, _has_uncertainty(ev)

    # Also catch explicit screen mentions like "a dashboard", "login screen"
    screen_hits = re.findall(
        r"\b(home\s*page|landing\s*page|shop\s*page|about\s*us|contact\s*page|dashboard|admin\s*panel|checkout\s*page|login\s*page|profile\s*page)\b",
        raw_request,
        flags=re.IGNORECASE,
    )
    if screen_hits:
        dedup = list(dict.fromkeys(s.strip() for s in screen_hits))
        ev = _find_sentence_for_match(sentences, dedup[0])
        return dedup, ev, _has_uncertainty(ev)
    return None


def _extract_colors_and_design(raw_request: str, sentences: list[str]) -> list[AIExtractedRequirement]:
    reqs: list[AIExtractedRequirement] = []
    # Color palette extraction
    color_match = re.search(
        r"(?:using|colors?|palette|theme)\s+(?:of\s+)?([a-z,\s]+?\band\s+[a-z]+|#[0-9a-fA-F]{3,6}(?:,\s*#[0-9a-fA-F]{3,6})*)",
        raw_request,
        flags=re.IGNORECASE,
    )
    common_colors = {"black", "white", "beige", "blue", "red", "green", "gray", "grey", "gold", "navy", "purple", "pink", "orange", "yellow", "indigo", "emerald", "slate", "cream"}
    if color_match:
        tokens = [t.strip(" .,") for t in re.split(r",|\band\b", color_match.group(1))]
        matched_colors = [t for t in tokens if t.lower() in common_colors or t.startswith("#")]
        if matched_colors:
            ev = _find_sentence_for_match(sentences, color_match.group(0))
            reqs.append(
                AIExtractedRequirement(
                    name="Color Palette",
                    category="Design",
                    description=f"Requested color palette: {', '.join(matched_colors)}.",
                    classification="Confirmed" if not _has_uncertainty(ev) else "Unclear",
                    evidence=ev,
                    explanation="Explicit color preferences stated in the client request.",
                )
            )

    # Subjective aesthetic sentence
    for sent in sentences:
        low = sent.lower()
        if any(w in low for w in ("design", "look", "style", "ui", "theme", "aesthetic")) and any(
            v in low for v in ("modern", "minimal", "simple", "attractive", "clean", "professional")
        ):
            reqs.append(
                AIExtractedRequirement(
                    name="Visual Style Direction",
                    category="Design",
                    description=f"Client requested a subjective visual style ({sent}). Concrete references or wireframes are not yet confirmed.",
                    classification="Unclear",
                    evidence=sent,
                    explanation="Contains subjective style adjectives that require design references or brand guidelines.",
                )
            )
            break

    # Device responsiveness
    device_match = re.search(
        r"\b(mobile\s+and\s+(?:computers?|desktop|laptops?)|responsive|desktop\s+and\s+mobile|cross[- ]platform|iOS\s+and\s+Android)\b",
        raw_request,
        flags=re.IGNORECASE,
    )
    if device_match:
        ev = _find_sentence_for_match(sentences, device_match.group(0))
        reqs.append(
            AIExtractedRequirement(
                name="Device & Responsive Support",
                category="Technical",
                description=f"Application must support: {device_match.group(0)}.",
                classification="Confirmed" if not _has_uncertainty(ev) else "Unclear",
                evidence=ev,
                explanation="Explicit target device compatibility stated by the client.",
            )
        )
    return reqs


def _extract_client_responsibilities(sentences: list[str]) -> list[AIExtractedRequirement]:
    reqs: list[AIExtractedRequirement] = []
    client_markers = (
        "client will provide",
        "client provides",
        "client is responsible",
        "we will provide",
        "we'll provide",
        "we will supply",
        "our team will provide",
        "we already have",
        "client will supply",
        "client will share",
    )
    for sent in sentences:
        low = sent.lower()
        if any(m in low for m in client_markers):
            reqs.append(
                AIExtractedRequirement(
                    name="Client-Provided Materials & Responsibilities",
                    category="Client Responsibilities",
                    description=f"Explicit client responsibility: {sent}",
                    classification="Confirmed" if not _has_uncertainty(sent) else "Unclear",
                    evidence=sent,
                    explanation="Explicitly assigned to the client; must not be treated as a developer deliverable.",
                )
            )
    return reqs


def _extract_features_and_workflows(raw_request: str, sentences: list[str]) -> list[AIExtractedRequirement]:
    reqs: list[AIExtractedRequirement] = []
    seen_names: set[str] = set()

    def add_req(name: str, cat: str, desc: str, cls: str, ev: str, expl: str) -> None:
        key = name.lower()
        if key in seen_names:
            return
        seen_names.add(key)
        reqs.append(
            AIExtractedRequirement(
                name=name,
                category=cat,
                description=desc,
                classification=cls,  # type: ignore[arg-type]
                evidence=ev,
                explanation=expl,
            )
        )

    feature_rules: list[tuple[str, str, str, str]] = [
        (r"\b(browse|catalog|categories|men'?s\s+and\s+women'?s\s+clothing|product\s+listing)\b", "Product Catalog & Browsing", "Functional Features", "Users can browse catalog items/categories."),
        (r"\b(product\s+images?\s+and\s+prices?|images?\s+and\s+prices?|product\s+details?)\b", "Product Media & Pricing Display", "Functional Features", "Display product images, pricing, and item details."),
        (r"\b(add\s+items?\s+to\s+a?\s*cart|shopping\s+cart|cart)\b", "Shopping Cart", "Functional Features", "Customers can add and manage items in a shopping cart."),
        (r"\b(place\s+online\s+orders?|online\s+orders?|checkout|order\s+placement)\b", "Online Ordering & Checkout", "Functional Features", "Customers can place online orders."),
        (r"\b(document\s+uploads?|upload\s+documents?|file\s+uploads?)\b", "Document Upload", "Functional Features", "Users can upload documents into the application."),
        (r"\b(status\s+updates?|track\s+status|order\s+tracking)\b", "Status Updates & Tracking", "Functional Features", "Users can view status updates."),
        (r"\b(dashboard|analytics\s+view|overview\s+panel)\b", "Dashboard", "Pages & Screens", "Interactive dashboard interface for users."),
        (r"\b(crm\s+integration|integrate\s+with\s+crm|crm)\b", "CRM Integration", "Integrations", "Integration with a CRM system is requested (provider not yet confirmed if unnamed)."),
        (r"\b(login|sign\s*up|authentication|user\s+accounts?|register)\b", "User Authentication", "Functional Features", "User sign-in/account functionality."),
        (r"\b(search|filter|filtering|sorting)\b", "Search & Filtering", "Functional Features", "Search and filter functionality."),
        (r"\b(notifications?|email\s+alerts?|sms\s+alerts?)\b", "Notifications", "Functional Features", "Automated user notifications or alerts."),
        (r"\b(admin\s+panel|manage\s+products|inventory\s+management)\b", "Admin Management", "Functional Features", "Administrative management capabilities."),
        (r"\b(payment\s+gateway|payments?|stripe|razorpay|paypal|upi|billing)\b", "Payment Processing", "Integrations", "Online payment processing capability."),
    ]

    for pattern, name, category, base_desc in feature_rules:
        m = re.search(pattern, raw_request, flags=re.IGNORECASE)
        if m:
            ev = _find_sentence_for_match(sentences, m.group(0))
            uncertain = _has_uncertainty(ev)
            # CRM or payment integration without a named provider is Confirmed that integration is requested,
            # OR Unclear if specifics are omitted. For CRM integration explicitly stated ("with ... CRM integration"),
            # keep feature Confirmed for the capability while flagging unresolved CRM provider in Decisions!
            if name == "CRM Integration" and not any(p in ev.lower() for p in KNOWN_TECH_OPTIONS["crm"]):
                cls = "Unclear" if uncertain else "Confirmed"
                expl = "CRM integration is explicitly requested; specific CRM provider and sync direction require confirmation."
            elif name == "Payment Processing" and not any(p in ev.lower() for p in KNOWN_TECH_OPTIONS["payment"]):
                cls = "Unclear"
                expl = "Payment processing is mentioned/implied, but provider and payment methods are unspecified."
            else:
                cls = "Unclear" if uncertain else "Confirmed"
                expl = (
                    "Mentioned with uncertainty/optional wording; requires client confirmation."
                    if uncertain
                    else "Explicitly requested in the original client statement."
                )
            add_req(name, category, f"{base_desc} (Source: \"{m.group(0)}\")", cls, ev, expl)

    # Check for workflow chains
    for sent in sentences:
        low = sent.lower()
        if any(k in low for k in ("able to", "workflow", "then", "before", "after")) and (
            "," in sent or " and " in low
        ):
            if any(k in low for k in ("cart", "order", "upload", "status", "submit", "approve")):
                add_req(
                    "Core User Workflow",
                    "Workflows",
                    f"Primary workflow derived from request: {sent}",
                    "Unclear" if _has_uncertainty(sent) else "Confirmed",
                    sent,
                    "End-to-end user action sequence described in the request.",
                )
                break

    return reqs


def _extract_decisions(raw_request: str, sentences: list[str]) -> list[AIExtractedDecision]:
    decisions: list[AIExtractedDecision] = []
    low = raw_request.lower()

    # 1. Payment gateway
    payment_mentioned = any(k in low for k in ("cart", "order", "orders", "store", "shop", "checkout", "payment", "pay", "subscription"))
    found_pay = [p.title() for p in KNOWN_TECH_OPTIONS["payment"] if re.search(rf"\b{re.escape(p)}\b", low)]
    if payment_mentioned:
        if len(found_pay) == 1:
            ev = _find_sentence_for_match(sentences, found_pay[0])
            if _has_uncertainty(ev) or "or " in ev.lower():
                decisions.append(
                    AIExtractedDecision(
                        topic="Payment Gateway",
                        status="Suggested",
                        mentioned_options=found_pay,
                        evidence=ev,
                        explanation=f"{found_pay[0]} was mentioned tentatively, not confirmed as final.",
                    )
                )
            else:
                decisions.append(
                    AIExtractedDecision(
                        topic="Payment Gateway",
                        status="Selected",
                        selected_option=found_pay[0],
                        mentioned_options=found_pay,
                        evidence=ev,
                        explanation=f"Client explicitly specified {found_pay[0]}.",
                    )
                )
        elif len(found_pay) > 1:
            ev = _find_sentence_for_match(sentences, found_pay[0])
            decisions.append(
                AIExtractedDecision(
                    topic="Payment Gateway",
                    status="Suggested",
                    mentioned_options=found_pay,
                    evidence=ev,
                    explanation="Multiple payment options were mentioned without selecting a single confirmed provider.",
                )
            )
        else:
            decisions.append(
                AIExtractedDecision(
                    topic="Payment Gateway & Checkout Method",
                    status="Unresolved",
                    explanation="Online ordering/commerce is requested, but no payment gateway (e.g., Razorpay, Stripe, UPI, COD) has been selected.",
                )
            )

    # 2. CRM / External Integrations
    if "crm" in low:
        found_crm = [c.title() for c in KNOWN_TECH_OPTIONS["crm"] if re.search(rf"\b{re.escape(c)}\b", low)]
        ev = _find_sentence_for_match(sentences, "crm")
        if len(found_crm) == 1 and not _has_uncertainty(ev):
            decisions.append(
                AIExtractedDecision(
                    topic="CRM Provider",
                    status="Selected",
                    selected_option=found_crm[0],
                    mentioned_options=found_crm,
                    evidence=ev,
                    explanation=f"Client explicitly named {found_crm[0]}.",
                )
            )
        else:
            decisions.append(
                AIExtractedDecision(
                    topic="CRM Provider & Integration Scope",
                    status="Suggested" if found_crm else "Unresolved",
                    mentioned_options=found_crm,
                    evidence=ev,
                    explanation="CRM integration is requested, but the specific CRM platform, API access, and synced fields are not decided.",
                )
            )

    # 3. Authentication Method
    found_auth = [a for a in KNOWN_TECH_OPTIONS["auth"] if re.search(rf"\b{re.escape(a)}\b", low)]
    needs_auth = any(k in low for k in ("portal", "dashboard", "login", "account", "upload", "orders", "admin"))
    if found_auth:
        ev = _find_sentence_for_match(sentences, found_auth[0])
        decisions.append(
            AIExtractedDecision(
                topic="Authentication Method",
                status="Suggested" if (_has_uncertainty(ev) or len(found_auth) > 1) else "Selected",
                selected_option=found_auth[0].title() if (len(found_auth) == 1 and not _has_uncertainty(ev)) else None,
                mentioned_options=[a.title() for a in found_auth],
                evidence=ev,
                explanation="Authentication method mentioned in request.",
            )
        )
    elif needs_auth:
        decisions.append(
            AIExtractedDecision(
                topic="Authentication & Access Control",
                status="Unresolved",
                explanation="Portal/ordering/dashboard features imply user accounts or admin access, but login method and user roles are unspecified.",
            )
        )

    # 4. Hosting / Platform
    found_host = [h.upper() if h in ("aws", "gcp") else h.title() for h in KNOWN_TECH_OPTIONS["hosting"] if re.search(rf"\b{re.escape(h)}\b", low)]
    if found_host:
        ev = _find_sentence_for_match(sentences, found_host[0])
        decisions.append(
            AIExtractedDecision(
                topic="Hosting & Infrastructure",
                status="Suggested" if (_has_uncertainty(ev) or len(found_host) > 1) else "Selected",
                selected_option=found_host[0] if (len(found_host) == 1 and not _has_uncertainty(ev)) else None,
                mentioned_options=found_host,
                evidence=ev,
                explanation="Hosting provider mentioned in request.",
            )
        )
    else:
        decisions.append(
            AIExtractedDecision(
                topic="Hosting & Domain Ownership",
                status="Unresolved",
                explanation="Hosting provider, domain setup, and ongoing maintenance ownership are not specified.",
            )
        )

    # 5. Content & Asset Responsibility (if not explicitly provided by client)
    has_client_assets = any(
        k in low for k in ("client will provide", "we will provide", "branding assets", "we already have", "our team will provide")
    )
    if not has_client_assets:
        decisions.append(
            AIExtractedDecision(
                topic="Content, Copy & Media Responsibility",
                status="Unresolved",
                explanation="Request does not specify whether the client or developer supplies text copy, product photos, and branding assets.",
            )
        )

    # 6. Approval & Acceptance Process
    if not any(k in low for k in ("acceptance criteria", "approval", "sign-off", "sign off", "definition of done")):
        decisions.append(
            AIExtractedDecision(
                topic="Review & Approval Process",
                status="Unresolved",
                explanation="No milestone sign-off or final acceptance criteria are defined.",
            )
        )

    return decisions


def extract_offline(raw_request: str, context: ProjectContextInput) -> AIExtractionPayload:
    """Run deterministic rules-based extraction on a raw client request."""
    sentences = _split_sentences(raw_request)
    low = raw_request.lower()
    requirements: list[AIExtractedRequirement] = []

    # 1. Project Name & Purpose
    project_name, name_ev = _extract_project_name(raw_request, context)
    first_sentence = sentences[0] if sentences else raw_request
    project_purpose = first_sentence if len(first_sentence) <= 220 else first_sentence[:217] + "..."

    if project_name != "To be confirmed" and name_ev:
        requirements.append(
            AIExtractedRequirement(
                name="Project Name",
                category="Project Overview",
                description=f"Project name explicitly stated as '{project_name}'.",
                classification="Confirmed",
                evidence=_find_sentence_for_match(sentences, name_ev),
                explanation="Directly named in the client's request.",
            )
        )
    elif project_name != "To be confirmed":
        requirements.append(
            AIExtractedRequirement(
                name="Project Name",
                category="Project Overview",
                description=f"Project title noted in optional workspace context: '{project_name}' (not stated in original client message).",
                classification="Unclear",
                evidence=None,
                explanation="Provided in optional context rather than the client's original text.",
            )
        )
    else:
        requirements.append(
            AIExtractedRequirement(
                name="Project Name",
                category="Project Overview",
                description="No explicit project or brand name was provided in the request.",
                classification="Missing",
                evidence=None,
                explanation="Required to identify the deliverable in the final brief.",
            )
        )

    requirements.append(
        AIExtractedRequirement(
            name="Project Purpose",
            category="Project Overview",
            description=project_purpose,
            classification="Confirmed",
            evidence=first_sentence,
            explanation="Core project intent extracted from the opening statement.",
        )
    )

    # 2. Target Audience
    aud_match = re.search(
        r"\b(customers|shoppers|students|teachers|doctors|patients|freelancers|agencies|employees|small businesses|b2b\s+clients|users)\b",
        raw_request,
        flags=re.IGNORECASE,
    )
    if aud_match:
        ev = _find_sentence_for_match(sentences, aud_match.group(0))
        requirements.append(
            AIExtractedRequirement(
                name="Target Audience",
                category="Target Audience",
                description=f"Primary end users referenced: {aud_match.group(0)}.",
                classification="Confirmed" if aud_match.group(0).lower() != "users" else "Unclear",
                evidence=ev,
                explanation="Audience group mentioned in the request.",
            )
        )
    else:
        requirements.append(
            AIExtractedRequirement(
                name="Target Audience",
                category="Target Audience",
                description="Target user group and personas are not defined.",
                classification="Missing",
                evidence=None,
                explanation="Knowing who uses the product shapes UX, accessibility, and content.",
            )
        )

    # 3. Pages / Screens
    pages_res = _extract_pages(raw_request, sentences)
    if pages_res:
        page_items, page_ev, page_uncertain = pages_res
        requirements.append(
            AIExtractedRequirement(
                name="Pages & Screens",
                category="Pages & Screens",
                description=f"Requested pages/screens: {', '.join(page_items)}.",
                classification="Unclear" if page_uncertain else "Confirmed",
                evidence=page_ev,
                explanation="Pages or screens explicitly listed in the client request.",
            )
        )
    else:
        requirements.append(
            AIExtractedRequirement(
                name="Pages & Screens",
                category="Pages & Screens",
                description="Specific pages, screens, or navigation structure are not listed.",
                classification="Missing",
                evidence=None,
                explanation="Page count and screen list directly impact scope and estimate.",
            )
        )

    # 4. Features, Workflows & Integrations
    requirements.extend(_extract_features_and_workflows(raw_request, sentences))

    # 5. Design & Technical Constraints
    requirements.extend(_extract_colors_and_design(raw_request, sentences))

    # 6. Client Responsibilities vs Developer Responsibilities
    client_resps = _extract_client_responsibilities(sentences)
    if client_resps:
        requirements.extend(client_resps)
    else:
        requirements.append(
            AIExtractedRequirement(
                name="Client-Provided Materials & Content",
                category="Client Responsibilities",
                description="Not stated who will provide copy, images, branding assets, or test data.",
                classification="Missing",
                evidence=None,
                explanation="Missing content ownership frequently delays project delivery.",
            )
        )

    # 7. Budget
    budget_res = _extract_budget(raw_request, sentences)
    if budget_res:
        val, ev, is_unclear = budget_res
        requirements.append(
            AIExtractedRequirement(
                name="Project Budget",
                category="Budget",
                description=f"Stated budget: {val}." if not is_unclear else f"Unclear budget statement: {val}.",
                classification="Unclear" if is_unclear else "Confirmed",
                evidence=ev,
                explanation="Exact currency and budget figure retained from client message." if not is_unclear else "Budget range or currency needs confirmation.",
            )
        )
    else:
        requirements.append(
            AIExtractedRequirement(
                name="Project Budget",
                category="Budget",
                description="No budget or cost constraint was specified.",
                classification="Missing",
                evidence=None,
                explanation="Essential for aligning scope and technology choices.",
            )
        )

    # 8. Deadline
    deadline_res = _extract_deadline(raw_request, sentences)
    if deadline_res:
        val, ev, is_unclear = deadline_res
        requirements.append(
            AIExtractedRequirement(
                name="Project Deadline",
                category="Timeline",
                description=f"Stated deadline: {val}." if not is_unclear else f"Vague timeline wording ('{val}') without a calendar date.",
                classification="Unclear" if is_unclear else "Confirmed",
                evidence=ev,
                explanation="Explicit deadline captured from client request." if not is_unclear else "Timeframe must be converted into an exact target date.",
            )
        )
    else:
        requirements.append(
            AIExtractedRequirement(
                name="Project Deadline",
                category="Timeline",
                description="No delivery deadline or target launch date was provided.",
                classification="Missing",
                evidence=None,
                explanation="Required to plan milestones and feasibility.",
            )
        )

    # 9. Acceptance Criteria
    if any(k in low for k in ("acceptance criteria", "definition of done", "test report", "verified by")):
        ev = _find_sentence_for_match(sentences, "test report" if "test report" in low else "acceptance")
        requirements.append(
            AIExtractedRequirement(
                name="Acceptance & Testing Materials",
                category="Acceptance Criteria",
                description=f"Testing/acceptance reference mentioned: {ev}",
                classification="Unclear",
                evidence=ev,
                explanation="Testing or report mentioned, though formal pass/fail sign-off criteria should still be confirmed.",
            )
        )
    else:
        requirements.append(
            AIExtractedRequirement(
                name="Acceptance Criteria",
                category="Acceptance Criteria",
                description="No formal Definition of Done or acceptance criteria specified.",
                classification="Missing",
                evidence=None,
                explanation="Clarifying sign-off criteria prevents end-of-project disputes.",
            )
        )

    # 10. Vague Language Detection
    vague_phrases: list[AIExtractedVaguePhrase] = []
    seen_vague: set[str] = set()
    for term, why, needs, question in VAGUE_TERM_CATALOG:
        m = re.search(rf"\b{re.escape(term)}\b", raw_request, flags=re.IGNORECASE)
        if m:
            matched_phrase = m.group(0)
            if matched_phrase.lower() in seen_vague:
                continue
            seen_vague.add(matched_phrase.lower())
            vague_phrases.append(
                AIExtractedVaguePhrase(
                    phrase=matched_phrase,
                    why_unclear=why,
                    needs_clarification=needs,
                    suggested_question=question,
                )
            )

    # 11. Decisions
    decisions = _extract_decisions(raw_request, sentences)

    # 12. Prioritised Clarification Questions (deduplicated & tied to actual gaps)
    questions: list[AIExtractedQuestion] = []
    seen_q_topics: set[str] = set()

    def add_q(topic_key: str, q_text: str, priority: str, why: str, topics: list[str]) -> None:
        if topic_key in seen_q_topics:
            return
        seen_q_topics.add(topic_key)
        questions.append(
            AIExtractedQuestion(
                question=q_text,
                priority=priority,  # type: ignore[arg-type]
                why_it_matters=why,
                related_topics=topics,
            )
        )

    for dec in decisions:
        if dec.status in ("Unresolved", "Suggested"):
            if "Payment" in dec.topic:
                add_q(
                    "payment",
                    "Which payment gateway and payment methods (e.g., UPI, cards, Razorpay, Stripe, Cash on Delivery) should be integrated?",
                    "High",
                    "Payment integration affects compliance, merchant accounts, fees, and checkout development effort.",
                    ["Payment Gateway", "Online Ordering", "Payment Processing"],
                )
            elif "CRM" in dec.topic:
                add_q(
                    "crm",
                    "Which CRM platform (e.g., HubSpot, Zoho, Salesforce) will be used, and what specific data needs to sync?",
                    "High",
                    "Each CRM has different APIs, authentication, and field mappings.",
                    ["CRM Integration", "CRM Provider"],
                )
            elif "Authentication" in dec.topic:
                add_q(
                    "auth",
                    "How should users sign in (email/password, OTP, Google/SSO), and what user roles/permissions are needed?",
                    "High",
                    "Access control determines security boundaries and dashboard visibility.",
                    ["Authentication", "User Authentication", "User Roles"],
                )
            elif "Hosting" in dec.topic:
                add_q(
                    "hosting",
                    "Who owns the domain and hosting account, and do you have a preferred hosting provider?",
                    "Medium",
                    "Clarifies deployment infrastructure and ongoing hosting costs.",
                    ["Hosting"],
                )
            elif "Content" in dec.topic:
                add_q(
                    "content",
                    "Will the client supply all text copy, logos, and product images, or should content creation be included in scope?",
                    "High",
                    "Missing client content is one of the most common causes of launch delays.",
                    ["Client-Provided Materials", "Content"],
                )
            elif "Approval" in dec.topic:
                add_q(
                    "approval",
                    "Who is the final decision-maker for design/feature sign-off, and what acceptance criteria define project completion?",
                    "Medium",
                    "Prevents endless revisions and defines a clear Definition of Done.",
                    ["Acceptance Criteria", "Review & Approval"],
                )

    for req in requirements:
        if req.classification == "Missing":
            if req.name == "Project Deadline":
                add_q(
                    "deadline",
                    "What is your target launch date or expected timeline, including any intermediate review milestones?",
                    "High",
                    "Timeline determines feature phasing and team allocation.",
                    ["Project Deadline", "Timeline"],
                )
            elif req.name == "Project Budget":
                add_q(
                    "budget",
                    "What is the approved budget range and preferred currency for this project?",
                    "High",
                    "Budget bounds scope, third-party tools, and architecture choices.",
                    ["Project Budget", "Budget"],
                )
            elif req.name == "Pages & Screens":
                add_q(
                    "pages",
                    "Which exact pages or screens are required for the initial launch?",
                    "High",
                    "Page count directly drives UI design and frontend effort.",
                    ["Pages & Screens"],
                )
            elif req.name == "Project Name":
                add_q(
                    "project_name",
                    "What is the official project or brand name to use across the brief and deliverables?",
                    "Low",
                    "Ensures accurate branding and documentation.",
                    ["Project Name"],
                )
            elif req.name == "Target Audience":
                add_q(
                    "audience",
                    "Who are the primary target users, and are there specific usability or language needs for them?",
                    "Medium",
                    "Shapes UI complexity, accessibility, and messaging.",
                    ["Target Audience"],
                )

    for vp in vague_phrases[:4]:
        if vp.phrase.lower() in ("modern", "minimal", "simple", "attractive", "clean", "professional"):
            add_q(
                f"vague_{vp.phrase.lower()}",
                vp.suggested_question,
                "Medium",
                vp.why_unclear,
                ["Visual Style Direction", "Design"],
            )
        elif vp.phrase.lower() in ("quickly", "asap", "soon"):
            add_q(
                "deadline",
                vp.suggested_question,
                "High",
                vp.why_unclear,
                ["Project Deadline", "Timeline"],
            )

    return AIExtractionPayload(
        project_name=project_name,
        project_purpose=project_purpose,
        target_audience=aud_match.group(0) if aud_match else "To be confirmed",
        requirements=requirements,
        vague_phrases=vague_phrases,
        decisions=decisions,
        questions=questions,
    )
