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
    "still discussing",
    "discussing whether",
    "deciding between",
    "undecided",
    "not yet decided",
    "not decided",
    "whether ",
    "to be decided",
    "to be confirmed",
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
        "Key user journeys and usability expectations.",
        "Which user tasks should feel straightforward, and what usability expectations should guide them?",
    ),
    (
        "user friendly",
        "General usability goal without measurable UX criteria or target user workflow constraints.",
        "Key user journeys and usability expectations.",
        "Which user tasks should feel straightforward, and what usability expectations should guide them?",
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
        "Expected page-load or response behavior and typical usage levels.",
        "What page-load or response expectations should apply, and what typical usage level should the application support?",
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
        "Information to protect and any security or privacy requirements already defined.",
        "Which information should be protected, and are any specific security or privacy requirements already defined?",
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
        "Primary user groups and the tasks they need to complete.",
        "Who are the primary users, and which tasks should be especially straightforward for them?",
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

NOTIFICATION_CHANNELS: list[tuple[str, str]] = [
    ("email", "Email"),
    ("sms", "SMS"),
    ("push notifications", "Push Notifications"),
    ("push alerts", "Push Notifications"),
    ("whatsapp", "WhatsApp"),
    ("in-app", "In-App"),
    ("slack", "Slack"),
]


def _split_sentences(text: str) -> list[str]:
    """Split text into sentences preserving original substrings."""
    parts = re.split(r"(?<=[.!?])\s+|\n+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def _has_uncertainty(text: str) -> bool:
    low = f" {text.lower()} "
    return any(marker in low for marker in UNCERTAINTY_MARKERS)


def _is_tentative_choice(text: str) -> bool:
    """Return True if text indicates an undecided or tentative choice among options."""
    if _has_uncertainty(text):
        return True
    return bool(re.search(r"\b(?:or|vs\.?|versus)\b", text.lower()))


def _clause_for_match(sentence: str, span_text: str) -> str:
    """Return the local clause containing span_text so sibling clauses don't taint certainty."""
    clauses = re.split(r"\s*;\s*|,\s+(?=(?:though|however|but|and\s+(?:we|they)\s+(?:are|might|may|could|optionally))\b)", sentence, flags=re.IGNORECASE)
    low_span = span_text.lower()
    for clause in clauses:
        if low_span in clause.lower():
            return clause
    return sentence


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


def _detect_currency(snippet: str, sentence: str) -> str:
    """Infer standard ISO currency code from a matched budget snippet and its sentence."""
    low_snip = snippet.lower()
    low_sent = sentence.lower()
    if "₹" in snippet or "rs" in low_snip or "inr" in low_snip or "rupee" in low_snip:
        return "INR"
    if "€" in snippet or "eur" in low_snip or "euro" in low_snip:
        return "EUR"
    if "£" in snippet or "gbp" in low_snip or "pound" in low_snip:
        return "GBP"
    if "$" in snippet or "usd" in low_snip or "dollar" in low_snip:
        for code in ("CAD", "AUD", "SGD", "NZD", "HKD"):
            if re.search(rf"\b{code}\b", low_sent, flags=re.IGNORECASE):
                return code
        return "USD"
    return "USD"


def _extract_budget(raw_request: str, sentences: list[str]) -> Optional[tuple[str, Optional[str], str, bool]]:
    """Return (formatted_budget, currency_code, evidence, is_unclear) or None."""
    # Match currency symbols or codes with numbers (preserving exact formatting)
    patterns = [
        r"(?:₹|Rs\.?|INR)\s?\d[\d,]*(?:\.\d+)?(?:\s?[kKlLmM]|\s?(?:lakhs?|crores?|thousand|million))?(?:\s?INR)?",
        r"(?:\$|USD)\s?\d[\d,]*(?:\.\d+)?(?:\s?[kKmM]|\s?(?:thousand|million))?(?:\s?USD)?",
        r"(?:€|EUR|£|GBP)\s?\d[\d,]*(?:\.\d+)?(?:\s?[kKmM])?(?:\s?(?:EUR|GBP))?",
        r"\d[\d,]*(?:\.\d+)?\s?(?:INR|USD|EUR|GBP|Rs\.?|rupees|dollars)\b",
    ]
    for pat in patterns:
        m = re.search(pat, raw_request, flags=re.IGNORECASE)
        if m:
            val = m.group(0).strip()
            ev = _find_sentence_for_match(sentences, val)
            currency = _detect_currency(val, ev)
            ev_low = ev.lower()
            unclear = (
                any(
                    w in ev_low
                    for w in (
                        "around",
                        "approx",
                        "approximately",
                        "roughly",
                        "maybe",
                        "flexible",
                        "estimated",
                        "estimate",
                        "tentative",
                        "tentatively",
                        "not confirmed",
                        "unconfirmed",
                        "not final",
                        "pending approval",
                    )
                )
                or bool(re.search(r"\babout\s+(?:₹|Rs\.?|INR|\$|USD|€|EUR|£|GBP|\d)", ev, flags=re.IGNORECASE))
                or bool(re.search(r"~\s*(?:₹|Rs\.?|INR|\$|USD|€|EUR|£|GBP)", ev, flags=re.IGNORECASE))
            )
            return val, currency, ev, unclear

    vague_budget = re.search(
        r"\b(low budget|tight budget|affordable|cheap|flexible budget|budget TBD|to be discussed)\b",
        raw_request,
        flags=re.IGNORECASE,
    )
    if vague_budget:
        ev = _find_sentence_for_match(sentences, vague_budget.group(0))
        return vague_budget.group(0), None, ev, True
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
    admin_screen_pattern = r"(?:admin(?:istration)?\s+dashboard|admin\s+panel|administration\s+panel)"
    m = re.search(
        r"(?:should\s+have|include|with|need|pages?\s*(?:are|:))\s+([A-Za-z0-9 ,&/\-]+?)\s+pages?\b",
        raw_request,
        flags=re.IGNORECASE,
    )
    if m:
        raw_list = m.group(1)
        items = [p.strip(" .") for p in re.split(r",|\band\b", raw_list) if p.strip(" .")]
        items = [
            item
            for item in items
            if not re.fullmatch(admin_screen_pattern, item, flags=re.IGNORECASE)
        ]
        if items:
            ev = _find_sentence_for_match(sentences, m.group(0))
            return items, ev, _has_uncertainty(ev)

    # Also catch explicit screen mentions like "admin dashboard", "a dashboard", "login screen"
    screen_hits = re.findall(
        r"\b(home\s*page|landing\s*page|shop\s*page|about\s*us|contact\s*page|admin(?:istration)?\s*dashboard|dashboard|admin\s*panel|checkout\s*page|login\s*page|profile\s*page)\b",
        raw_request,
        flags=re.IGNORECASE,
    )
    if screen_hits:
        dedup = list(dict.fromkeys(s.strip() for s in screen_hits))
        page_screens = [
            screen
            for screen in dedup
            if not re.fullmatch(admin_screen_pattern, screen, flags=re.IGNORECASE)
        ]
        if page_screens:
            ev = _find_sentence_for_match(sentences, page_screens[0])
            return page_screens, ev, _has_uncertainty(ev)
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


def _extract_quality_requirements(sentences: list[str]) -> list[AIExtractedRequirement]:
    """Extract explicit usability, security, and performance expectations."""
    quality_rules: tuple[tuple[str, str, str, str], ...] = (
        (
            "Usability",
            "Design",
            r"\b(?:easy\s+for\s+(?:everyone|anyone|all(?:\s+users?)?|customers?|staff|users?)\s+to\s+use|easy\s+to\s+use|straightforward(?:\s+for\s+(?:everyone|anyone|customers?|staff|users?)(?:\s+and\s+(?:customers?|staff|users?))?)?|user[- ]friendly|intuitive(?:\s+to\s+use)?|simple\s+to\s+use)\b",
            "Specific user tasks and usability criteria are not specified.",
        ),
        (
            "Security",
            "Technical",
            r"\b(?:protect(?:s|ed|ing)?\s+(?:customer|client|user|personal|private|sensitive)\s+(?:information|data|details)|keep(?:s|ing)?\s+(?:uploaded\s+)?(?:documents?|files?|information|data)\s+(?:confidential|private|secure)|(?:customer|client|user|personal|sensitive)\s+(?:information|data)\s+(?:must\s+be\s+)?(?:protected|confidential|private)|secure(?:ly)?\s+(?:store|handle|protect)\s+(?:customer|client|user|personal|sensitive)?\s*(?:information|data|documents?|files?)|security|secure)\b",
            "Specific information scope, access rules, and security or privacy requirements are not specified.",
        ),
        (
            "Performance",
            "Technical",
            r"\b(?:(?:(?:pages?|site|website|app|application|system|portal|dashboard|it|the\s+system)\s+)?(?:load|loads|loading|respond|responds|run|runs|perform|performs)\s+(?:quickly|fast|without\s+(?:long|noticeable|significant)\s+delays?)|(?:quick|fast)\s+(?:page\s+)?loads?|(?:quickly|fast)\s+(?:load|loads|respond|responds|run|runs|perform|performs)\b|without\s+(?:long|noticeable|significant)\s+delays?|(?:be|remain|stay|feel)\s+(?:very\s+)?fast\b|(?:and|or)\s+(?:very\s+)?fast\b|(?:fast|quick|responsive)\s+(?:website|site|app|application|system|portal|page|response|performance)\b|low[- ]latency)\b",
            "Numeric response-time and expected usage targets are not specified.",
        ),
    )

    requirements: list[AIExtractedRequirement] = []
    for name, category, pattern, unspecified_details in quality_rules:
        for sentence in sentences:
            match = re.search(pattern, sentence, flags=re.IGNORECASE)
            if not match:
                continue
            clause = _clause_for_match(sentence, match.group(0))
            uncertain = _has_uncertainty(clause)
            expectation = re.sub(
                r"^(?:and|or)\s+",
                "",
                match.group(0),
                flags=re.IGNORECASE,
            ).strip()
            requirements.append(
                AIExtractedRequirement(
                    name=name,
                    category=category,
                    description=f"Requested expectation: {expectation}. {unspecified_details}",
                    classification="Unclear" if uncertain else "Confirmed",
                    evidence=sentence,
                    explanation=(
                        "The expectation is tentative and needs confirmation."
                        if uncertain
                        else "The high-level expectation is explicit; its detailed criteria remain unspecified."
                    ),
                )
            )
            break
    return requirements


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


def _extract_notification_channel(sentences: list[str]) -> Optional[tuple[list[str], str, bool]]:
    """Detect notification delivery channels and whether selection is tentative/unresolved."""
    for sent in sentences:
        if not re.search(
            r"\b(notifications?|receive\s+updates?|customer\s+updates?|notify|alerts?|sent\s+(?:by|via)|channel)\b",
            sent,
            flags=re.IGNORECASE,
        ):
            continue
        cleaned = re.sub(r"\bemail\s*(?:/|and\s+password|login|sign\s*in)\b", "", sent, flags=re.IGNORECASE)
        found: list[str] = []
        for pat, label in NOTIFICATION_CHANNELS:
            if re.search(rf"\b{re.escape(pat)}\b", cleaned, flags=re.IGNORECASE):
                if label not in found:
                    found.append(label)
        if found:
            unclear = (len(found) > 1 and _is_tentative_choice(sent)) or (
                len(found) == 1 and _has_uncertainty(sent)
            )
            return found, sent, unclear
    return None


def _extract_user_groups(raw_request: str, sentences: list[str]) -> tuple[str, list[AIExtractedRequirement]]:
    """Extract all external and internal user groups with verbatim evidence."""
    group_patterns: list[tuple[str, str, str]] = [
        # Internal / administration groups (specific -> general)
        (r"\binternal\s+administration\s+team\b", "Internal administration team", "internal"),
        (r"\binternal\s+admin\s+team\b", "Internal admin team", "internal"),
        (r"\badministration\s+team\b", "Administration team", "internal"),
        (r"\badmin\s+team\b", "Admin team", "internal"),
        (r"\binternal\s+staff\b", "Internal staff", "internal"),
        (r"\binternal\s+team\b", "Internal team", "internal"),
        (r"\binternal\s+users\b", "Internal users", "internal"),
        (r"\badministrators\b", "Administrators", "internal"),
        (r"\badmins\b", "Admins", "internal"),
        (r"\bsupport\s+team\b", "Support team", "internal"),
        (r"\boperations\s+team\b", "Operations team", "internal"),
        (r"\bback[- ]office\s+(?:team|staff|users)\b", "Back-office team", "internal"),
        (r"\bmoderators\b", "Moderators", "internal"),
        (r"\bmanagers\b", "Managers", "internal"),
        (r"\bstaff\b", "Staff", "internal"),
        (r"\bemployees\b", "Employees", "internal"),
        # External / end-user groups
        (r"\bb2b\s+clients\b", "B2B clients", "external"),
        (r"\bcustomers\b", "Customers", "external"),
        (r"\bcustomer\s+(?:portal|login|updates?|requests?|accounts?)\b", "Customers", "external"),
        (r"\bshoppers\b", "Shoppers", "external"),
        (r"\bstudents\b", "Students", "external"),
        (r"\bteachers\b", "Teachers", "external"),
        (r"\bdoctors\b", "Doctors", "external"),
        (r"\bpatients\b", "Patients", "external"),
        (r"\bfreelancers\b", "Freelancers", "external"),
        (r"\bagencies\b", "Agencies", "external"),
        (r"\bsmall\s+businesses\b", "Small businesses", "external"),
        (r"\b(?:for|used\s+by)\s+clients\b|\bclient\s+portal\b", "Clients", "external"),
        (r"\bmembers\b", "Members", "external"),
        (r"\bparents\b", "Parents", "external"),
        (r"\bvendors\b", "Vendors", "external"),
    ]

    matches: list[tuple[int, str, str, str]] = []
    occupied_spans: list[tuple[int, int]] = []
    seen_labels: set[str] = set()

    for pat, label, role_kind in group_patterns:
        for m in re.finditer(pat, raw_request, flags=re.IGNORECASE):
            s, e = m.start(), m.end()
            if any(os <= s and e <= oe for os, oe in occupied_spans):
                continue
            occupied_spans.append((s, e))
            key = label.lower()
            if key not in seen_labels:
                seen_labels.add(key)
                matches.append((s, label, m.group(0), role_kind))
            break

    # Fallback actor-form "admin" if no more specific internal group was matched
    if not any(rk == "internal" for _, _, _, rk in matches):
        m_admin = re.search(
            r"\b(?:used\s+by|for)\s+admin\b|\badmin\s+(?:can|will|should|must|needs?|manages?|views?)\b",
            raw_request,
            flags=re.IGNORECASE,
        )
        if m_admin:
            matches.append((m_admin.start(), "Admin", m_admin.group(0), "internal"))

    matches.sort(key=lambda item: item[0])

    def _best_sentence(span: str, label: str) -> str:
        candidates = [s for s in sentences if span.lower() in s.lower() or label.lower() in s.lower()]
        if not candidates:
            return _find_sentence_for_match(sentences, span)
        resp_words = ("manage", "review", "approve", "dashboard", "upload", "track", "log in", "login", "receive", "needs", "can", "should")
        for cand in candidates:
            if any(w in cand.lower() for w in resp_words):
                return cand
        return candidates[0]

    reqs: list[AIExtractedRequirement] = []
    if matches:
        labels = [label for _, label, _, _ in matches]
        first_ev = _find_sentence_for_match(sentences, matches[0][2])
        if len(labels) == 1 and matches[0][3] == "external":
            reqs.append(
                AIExtractedRequirement(
                    name="Target Audience",
                    category="Target Audience",
                    description=f"Primary end users referenced: {labels[0]}.",
                    classification="Confirmed",
                    evidence=first_ev,
                    explanation="Audience group mentioned in the request.",
                )
            )
        else:
            reqs.append(
                AIExtractedRequirement(
                    name="Target Audience",
                    category="Target Audience",
                    description=f"Identified user groups: {', '.join(labels)}.",
                    classification="Confirmed",
                    evidence=first_ev,
                    explanation="Both end-user and/or internal user groups explicitly identified in the request.",
                )
            )
            for _, label, span, role_kind in matches:
                ev = _best_sentence(span, label)
                role_label = " ".join(w.capitalize() if w.lower() not in ("b2b",) else "B2B" for w in label.split())
                reqs.append(
                    AIExtractedRequirement(
                        name=f"User Role: {role_label}",
                        category="User Roles",
                        description=f"{'Internal' if role_kind == 'internal' else 'External'} user group: {label}.",
                        classification="Unclear" if _has_uncertainty(_clause_for_match(ev, span)) else "Confirmed",
                        evidence=ev,
                        explanation="User group and responsibilities explicitly described in the request.",
                    )
                )
        return ", ".join(labels), reqs

    generic_users = re.search(r"\busers\b", raw_request, flags=re.IGNORECASE)
    if generic_users:
        ev = _find_sentence_for_match(sentences, generic_users.group(0))
        reqs.append(
            AIExtractedRequirement(
                name="Target Audience",
                category="Target Audience",
                description=f"Primary end users referenced: {generic_users.group(0)}.",
                classification="Unclear",
                evidence=ev,
                explanation="Generic 'users' mentioned without specifying concrete personas or roles.",
            )
        )
        return generic_users.group(0), reqs

    reqs.append(
        AIExtractedRequirement(
            name="Target Audience",
            category="Target Audience",
            description="Target user group and personas are not defined.",
            classification="Missing",
            evidence=None,
            explanation="Knowing who uses the product shapes UX, accessibility, and content.",
        )
    )
    return "To be confirmed", reqs


def _extract_features_and_workflows(raw_request: str, sentences: list[str]) -> list[AIExtractedRequirement]:
    reqs: list[AIExtractedRequirement] = []
    seen_names: set[str] = set()
    claimed_spans: list[tuple[int, int]] = []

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

    def first_unclaimed_match(pattern: str, skip_claimed: bool = False) -> Optional[re.Match[str]]:
        for m in re.finditer(pattern, raw_request, flags=re.IGNORECASE):
            if skip_claimed and any(cs <= m.start() and m.end() <= ce for cs, ce in claimed_spans):
                continue
            return m
        return None

    # (pattern, name, category, base_desc, claim_span, skip_if_claimed)
    feature_rules: list[tuple[str, str, str, str, bool, bool]] = [
        (r"\b(browse|catalog|categories|men'?s\s+and\s+women'?s\s+clothing|product\s+listing)\b", "Product Catalog & Browsing", "Functional Features", "Users can browse catalog items/categories.", False, False),
        (r"\b(product\s+images?\s+and\s+prices?|images?\s+and\s+prices?|product\s+details?)\b", "Product Media & Pricing Display", "Functional Features", "Display product images, pricing, and item details.", False, False),
        (r"\b(add\s+items?\s+to\s+a?\s*cart|shopping\s+cart|cart)\b", "Shopping Cart", "Functional Features", "Customers can add and manage items in a shopping cart.", False, False),
        (r"\b(place\s+online\s+orders?|online\s+orders?|checkout|order\s+placement)\b", "Online Ordering & Checkout", "Functional Features", "Customers can place online orders.", False, False),
        (r"\b(customer\s+log\s*in|customers?\s+(?:can|should\s+be\s+able\s+to|to)\s+log\s*in|customer\s+sign\s*in|customer\s+authentication|customer\s+accounts?)\b", "Customer Login", "Functional Features", "Customers can sign in to access their accounts.", True, False),
        (r"\b(log\s*in|sign\s*in|sign\s*up|authentication|user\s+accounts?|register)\b", "User Authentication", "Functional Features", "User sign-in/account functionality.", False, True),
        (r"\b(document\s+uploads?|upload(?:ing)?\s+(?:supporting\s+)?documents?|file\s+uploads?|upload\s+files?|attach\s+documents?|submit\s+documents?)\b", "Document Upload", "Functional Features", "Users can upload documents into the application.", False, False),
        (r"\b(request\s+status\s+tracking|check(?:ing)?\s+(?:(?:the\s+)?status\s+of\s+(?:(?:their|the|customer)\s+)?(?:requests?|submissions?|applications?|cases?)|(?:the\s+)?(?:request|submission|application|case)\s+status)|(?:see|seeing|follow|following|track|tracking|view|viewing|check|checking)\s+(?:(?:the|their)\s+)?(?:progress|status)(?:\s+of\s+(?:(?:their|the|customer)\s+)?(?:requests?|submissions?|applications?|cases?))?|(?:progress|status)\s+of\s+(?:(?:their|the|customer)\s+)?(?:requests?|submissions?|applications?|cases?)|track(?:ing)?\s+(?:their\s+|the\s+)?request\s+status|track(?:ing)?\s+(?:the\s+)?status\s+of\s+(?:their\s+)?requests?|track\s+(?:their\s+)?(?:requests?|submissions?)|request\s+tracking)\b", "Request Status Tracking", "Functional Features", "Customers can check the progress or status of their requests.", True, False),
        (r"\b(status\s+updates?|track\s+status|status\s+tracking|order\s+tracking)\b", "Status Updates & Tracking", "Functional Features", "Users can view status updates.", False, True),
        (r"\b(admin(?:istration)?\s+dashboard|admin\s+panel|administration\s+panel)\b", "Admin Dashboard", "Pages & Screens", "Dedicated dashboard interface for the administration team.", True, False),
        (r"\b(dashboard|analytics\s+view|overview\s+panel)\b", "Dashboard", "Pages & Screens", "Interactive dashboard interface for users.", False, True),
        (r"\b(customer\s+management|customer(?:s)?\s+and\s+request\s+management|manag(?:e|es|ing)\s+customers?|manag(?:e|es|ing)\s+customer\s+accounts?|client\s+management|manag(?:e|es|ing)\s+clients?)\b", "Customer Management", "Functional Features", "Administrators can view and manage customer accounts and records.", False, False),
        (r"\b(request\s+management|customer(?:s)?\s+and\s+request\s+management|manag(?:e|es|ing)\s+(?:customer\s+)?requests?|manag(?:e|es|ing)\s+customers?\s+and\s+(?:their\s+)?requests?|handle(?:s|d|ing)?\s+(?:customer|client)?\s*(?:requests?|submissions?)|oversee(?:s|ing)?\s+(?:customer|client)?\s*(?:requests?|submissions?)|review(?:s|ing)?\s+(?:and\s+(?:update|manage)\s+)?requests?|manag(?:e|es|ing)\s+submissions?)\b", "Request Management", "Functional Features", "Administrators can review, update, and manage submitted requests.", False, False),
        (r"\b(crm\s+integration|integrat(?:e|es|ed|ing)\s+(?:with\s+)?(?:our\s+)?(?:existing\s+)?crm|connect(?:s|ed|ing)?\s+(?:with\s+)?(?:our\s+)?(?:existing\s+)?crm|crm)\b", "CRM Integration", "Integrations", "Integration with the requested CRM system; provider and integration behavior are not yet confirmed.", False, False),
        (r"\b(search|filter|filtering|sorting)\b", "Search & Filtering", "Functional Features", "Search and filter functionality.", False, False),
        (r"\b(manage\s+products|inventory\s+management)\b", "Admin Management", "Functional Features", "Administrative product and inventory management capabilities.", False, False),
        (r"\b(payment\s+gateway|payments?|stripe|razorpay|paypal|upi|billing)\b", "Payment Processing", "Integrations", "Online payment processing capability.", False, False),
    ]

    for pattern, name, category, base_desc, claim_span, skip_claimed in feature_rules:
        m = first_unclaimed_match(pattern, skip_claimed=skip_claimed)
        if m:
            if claim_span:
                claimed_spans.append((m.start(), m.end()))
            ev = _find_sentence_for_match(sentences, m.group(0))
            clause = _clause_for_match(ev, m.group(0))
            uncertain = _has_uncertainty(clause)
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
            if name == "Customer Management":
                base_desc = "The administration team can manage customer records."
            elif name == "Request Management":
                base_desc = "The administration team can manage customer requests."
            elif name == "Customer Updates":
                base_desc = "Customers can receive the requested updates."
            add_req(name, category, f"{base_desc} (Source: \"{m.group(0)}\")", cls, ev, expl)

    # Customer Updates / Notifications vs Notification Channel
    cust_updates_m = re.search(
        r"\b(customers?\s+(?:to\s+)?receive\s+updates?|customer\s+updates?|send\s+updates?\s+to\s+customers?|keep\s+customers?\s+updated|notify\s+customers?|customer\s+notifications?|(?<!admin\s)\breceive\s+updates?)\b",
        raw_request,
        flags=re.IGNORECASE,
    )
    notif_m = re.search(
        r"\b(notifications?|email\s+alerts?|sms\s+alerts?|push\s+notifications?)\b",
        raw_request,
        flags=re.IGNORECASE,
    )
    requested_notifications_m = re.search(
        r"\b(?:(?:customers?|clients?|users?)\s+(?:(?:should|can|will|must)\s+|need\s+to\s+|want\s+to\s+)?receive\s+(?:(?:email|sms|push|in[- ]app)\s+)?notifications?|(?:send|provide|deliver)\s+(?:(?:email|sms|push|in[- ]app)\s+)?notifications?\s+to\s+(?:customers?|clients?|users?)|(?:customer|client|user)\s+notifications?\s+(?:are\s+)?(?:needed|required|requested))\b",
        raw_request,
        flags=re.IGNORECASE,
    )
    if cust_updates_m:
        ev = _find_sentence_for_match(sentences, cust_updates_m.group(0))
        clause = _clause_for_match(ev, cust_updates_m.group(0))
        is_channel_only = bool(
            re.search(
                r"\b(?:whether|discussing|deciding)\b.*\b(?:sent|delivered|send)\s+(?:by|via|over|through)\b",
                clause,
                flags=re.IGNORECASE,
            )
        )
        uncertain = _has_uncertainty(clause) and not is_channel_only
        add_req(
            "Customer Updates",
            "Functional Features",
            f'Customers can receive the requested updates. (Source: "{cust_updates_m.group(0)}")',
            "Unclear" if uncertain else "Confirmed",
            ev,
            (
                "Mentioned with uncertainty/optional wording; requires client confirmation."
                if uncertain
                else "Explicitly requested that customers receive updates/notifications."
            ),
        )
    if requested_notifications_m:
        ev = _find_sentence_for_match(sentences, requested_notifications_m.group(0))
        clause = _clause_for_match(ev, requested_notifications_m.group(0))
        channel_options_under_discussion = bool(
            _extract_notification_channel([ev])
            and re.search(r"\b(?:still\s+discussing|discussing\s+whether|deciding\s+between)\b", clause, flags=re.IGNORECASE)
        )
        explicitly_tentative = any(
            marker in clause.lower()
            for marker in ("maybe", "might", "could", "possibly", "perhaps", "optionally", "optional", "nice to have")
        )
        add_req(
            "Notifications",
            "Functional Features",
            "Customers are requested to receive notifications; the delivery channel is a separate decision.",
            "Unclear" if explicitly_tentative else "Confirmed",
            ev,
            (
                "Mentioned with uncertainty/optional wording; requires client confirmation."
                if explicitly_tentative
                else (
                    "Notification capability is requested; only its delivery channel remains undecided."
                    if channel_options_under_discussion
                    else "Notification capability is explicitly requested."
                )
            ),
        )
    elif not cust_updates_m and notif_m:
        ev = _find_sentence_for_match(sentences, notif_m.group(0))
        clause = _clause_for_match(ev, notif_m.group(0))
        is_channel_only = bool(
            re.search(
                r"\b(?:whether|discussing|deciding)\b.*\b(?:sent|delivered|send)\s+(?:by|via|over|through)\b",
                clause,
                flags=re.IGNORECASE,
            )
        )
        if not is_channel_only:
            uncertain = _has_uncertainty(clause)
            add_req(
                "Notifications",
                "Functional Features",
                "Automated user notifications or alerts.",
                "Unclear" if uncertain else "Confirmed",
                ev,
                (
                    "Mentioned with uncertainty/optional wording; requires client confirmation."
                    if uncertain
                    else "Notification capability is explicitly requested; delivery channel may still need confirmation."
                ),
            )

    channel_info = _extract_notification_channel(sentences)
    if channel_info:
        channels, chan_ev, chan_unclear = channel_info
        if chan_unclear:
            add_req(
                "Notification Channel",
                "Functional Features",
                f"Notification delivery channel is undecided (options mentioned: {', '.join(channels)}).",
                "Unclear",
                chan_ev,
                "Notification updates are required, but the delivery channel has not been selected.",
            )

    # Check for sequential multi-step workflow chains (do not merge plain feature lists)
    for sent in sentences:
        low = sent.lower()
        if any(k in low for k in ("workflow", "then", "before", "after", "once submitted", "step-by-step")) and (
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
        if len(found_crm) == 1 and not _is_tentative_choice(ev):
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

    # 3. Notification Channel
    channel_info = _extract_notification_channel(sentences)
    has_notifications = bool(
        re.search(
            r"\b(notifications?|receive\s+updates?|customer\s+updates?|notify\s+customers?|email\s+alerts?|sms\s+alerts?)\b",
            low,
        )
    )
    if channel_info:
        channels, chan_ev, chan_unclear = channel_info
        if chan_unclear:
            decisions.append(
                AIExtractedDecision(
                    topic="Notification Channel",
                    status="Suggested",
                    selected_option=None,
                    mentioned_options=channels,
                    evidence=chan_ev,
                    explanation="Notification channel options were mentioned under discussion without a final selection.",
                )
            )
        else:
            decisions.append(
                AIExtractedDecision(
                    topic="Notification Channel",
                    status="Selected",
                    selected_option=", ".join(channels),
                    mentioned_options=channels,
                    evidence=chan_ev,
                    explanation=f"Client explicitly specified notification channel: {', '.join(channels)}.",
                )
            )
    elif has_notifications:
        decisions.append(
            AIExtractedDecision(
                topic="Notification Channel",
                status="Unresolved",
                explanation="Customer notifications/updates are requested, but the delivery channel (e.g., Email, SMS, in-app) has not been specified.",
            )
        )

    # 4. Authentication Method
    found_auth = [a for a in KNOWN_TECH_OPTIONS["auth"] if re.search(rf"\b{re.escape(a)}\b", low)]
    needs_auth = any(k in low for k in ("portal", "dashboard", "login", "account", "upload", "orders", "admin"))
    if found_auth:
        ev = _find_sentence_for_match(sentences, found_auth[0])
        is_tentative = _is_tentative_choice(ev) or len(found_auth) > 1
        decisions.append(
            AIExtractedDecision(
                topic="Authentication Method",
                status="Suggested" if is_tentative else "Selected",
                selected_option=found_auth[0].title() if not is_tentative else None,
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

    # 5. Hosting / Platform
    found_host = [h.upper() if h in ("aws", "gcp") else h.title() for h in KNOWN_TECH_OPTIONS["hosting"] if re.search(rf"\b{re.escape(h)}\b", low)]
    if found_host:
        ev = _find_sentence_for_match(sentences, found_host[0])
        is_tentative = _is_tentative_choice(ev) or len(found_host) > 1
        decisions.append(
            AIExtractedDecision(
                topic="Hosting & Infrastructure",
                status="Suggested" if is_tentative else "Selected",
                selected_option=found_host[0] if not is_tentative else None,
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

    # 2. Target Audience & User Groups
    target_audience_str, audience_reqs = _extract_user_groups(raw_request, sentences)
    requirements.extend(audience_reqs)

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
        has_dedicated_admin_screen = bool(
            re.search(
                r"\b(?:admin(?:istration)?\s+dashboard|admin\s+panel|administration\s+panel)\b",
                raw_request,
                flags=re.IGNORECASE,
            )
        )
        if not has_dedicated_admin_screen:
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
    requirements.extend(_extract_quality_requirements(sentences))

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
        val, currency, ev, is_unclear = budget_res
        if currency:
            budget_label = val if currency.lower() in val.lower() else f"{val} ({currency})"
        else:
            budget_label = val

        if not is_unclear:
            desc = f"Stated budget: {budget_label}."
            expl = "Exact currency and budget figure retained from client message."
        elif currency:
            desc = f"Approximate budget: {budget_label}. Final approved budget: To be confirmed."
            expl = f"Approximate budget of {budget_label} retained from client request; final approved budget requires confirmation."
        else:
            desc = f"Unclear budget statement: {val}. Final approved budget: To be confirmed."
            expl = "Budget amount and currency need confirmation."

        requirements.append(
            AIExtractedRequirement(
                name="Project Budget",
                category="Budget",
                description=desc,
                classification="Unclear" if is_unclear else "Confirmed",
                evidence=ev,
                explanation=expl,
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
                    "Which CRM provider should connect, and what information or workflows should sync with the portal?",
                    "High",
                    "The provider and expected integration behavior are not yet specified.",
                    ["CRM Integration", "CRM Provider"],
                )
            elif "Notification Channel" in dec.topic:
                opts = ", ".join(dec.mentioned_options) if dec.mentioned_options else "Email, SMS, or in-app"
                add_q(
                    "notification_channel",
                    f"Which notification channel(s) should be used for customer updates ({opts})?",
                    "High",
                    "Notification channel selection determines messaging provider integrations, delivery costs, and required customer contact fields.",
                    ["Notification Channel", "Customer Updates", "Notifications"],
                )
            elif "Authentication" in dec.topic:
                add_q(
                    "auth",
                    "Which sign-in method should customers use, and what additional permissions should each identified user group have?",
                    "High",
                    "Access control determines security boundaries and dashboard visibility.",
                    ["Customer Login", "Authentication", "User Roles"],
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
                    "What acceptance criteria will define completion, and who will approve the final work?",
                    "Medium",
                    "Prevents endless revisions and defines a clear Definition of Done.",
                    ["Acceptance Criteria", "Review & Approval"],
                )

    for req in requirements:
        if req.classification == "Unclear" and req.name == "Project Budget":
            add_q(
                "budget",
                f"Please confirm the final approved budget and currency ({req.description}).",
                "High",
                "Confirming the approximate budget avoids scope misalignment during implementation.",
                ["Project Budget", "Budget"],
            )
        elif req.classification == "Missing":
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
                    "Who are the primary target users, and are there specific language or content needs for them?",
                    "Medium",
                    "Shapes interface complexity, content, and messaging.",
                    ["Target Audience"],
                )

    quality_questions = {
        "Usability": (
            "usability",
            "Which user groups and tasks should the experience make straightforward, and what usability expectations should guide them?",
            "Medium",
            "Clarifies which users and tasks the usability expectation should address.",
            ["Usability", "Design", "Target Audience"],
        ),
        "Security": (
            "security",
            "Which customer or uploaded information needs protection, and are any specific security or privacy requirements already defined?",
            "High",
            "Clarifies the information and protection requirements without assuming a standard or control.",
            ["Security", "Technical"],
        ),
        "Performance": (
            "performance",
            "What performance expectations should apply to page loading and response, and what typical usage level should the application support?",
            "Medium",
            "Clarifies performance expectations and usage context without assuming numeric targets.",
            ["Performance", "Technical"],
        ),
    }
    for req in requirements:
        question = quality_questions.get(req.name)
        if question:
            topic_key, q_text, priority, why, topics = question
            add_q(topic_key, q_text, priority, why, topics)

    visual_style_terms = {"modern", "minimal", "simple", "attractive", "clean", "professional"}
    visual_vague = [vp for vp in vague_phrases if vp.phrase.lower() in visual_style_terms]
    if visual_vague:
        add_q(
            "visual_style",
            "What visual references or brand guidance should clarify the requested design style?",
            "Medium",
            "Style words can be interpreted differently without concrete references.",
            ["Visual Style Direction"],
        )

    for vp in vague_phrases[:4]:
        if vp.phrase.lower() in ("quickly", "asap", "soon"):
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
        target_audience=target_audience_str,
        requirements=requirements,
        vague_phrases=vague_phrases,
        decisions=decisions,
        questions=questions,
    )
