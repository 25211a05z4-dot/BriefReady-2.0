"""Tests for requirement extraction accuracy, evidence traceability, and edge cases."""

import pytest

from app.analyzer import analyze_request
from app.config import Settings
from app.models import AnalyzeRequestInput

OFFLINE_SETTINGS = Settings(
    gemini_api_key="",
    gemini_model="gemini-2.5-flash",
    app_host="127.0.0.1",
    app_port=8000,
    max_request_chars=25000,
)

SAMPLE_A_URBAN_THREADS = (
    "Create an online clothing store called Urban Threads. "
    "It should have Home, Shop, About Us and Contact pages. "
    "Customers should be able to browse men's and women's clothing, "
    "view product images and prices, add items to a cart and place online orders. "
    "The design should be modern and minimal, using black, white and beige. "
    "It should work on mobile and computers. Our budget is ₹40,000."
)

SAMPLE_B_CUSTOMER_PORTAL = (
    "We need a customer portal with document uploads, status updates, "
    "CRM integration and a dashboard. The deadline is December 15, 2026. "
    "Our budget is $25,000. The client will provide branding assets and the test report."
)


def test_sample_a_urban_threads():
    res = analyze_request(AnalyzeRequestInput(raw_request=SAMPLE_A_URBAN_THREADS), settings=OFFLINE_SETTINGS)
    assert res.mode == "offline"
    assert res.summary.project_name == "Urban Threads"

    req_by_name = {r.name: r for r in res.requirements}
    assert "Pages & Screens" in req_by_name
    assert "Home" in req_by_name["Pages & Screens"].description
    assert "Shop" in req_by_name["Pages & Screens"].description
    assert "About Us" in req_by_name["Pages & Screens"].description
    assert "Contact" in req_by_name["Pages & Screens"].description

    assert "Product Catalog & Browsing" in req_by_name
    assert "Shopping Cart" in req_by_name
    assert "Online Ordering & Checkout" in req_by_name

    # Budget retains exact currency & amount
    assert "Project Budget" in req_by_name
    assert req_by_name["Project Budget"].classification == "Confirmed"
    assert "₹40,000" in req_by_name["Project Budget"].description

    # Color & device preferences retained
    assert "Color Palette" in req_by_name
    assert "Device & Responsive Support" in req_by_name

    # Missing payment gateway must NOT be invented as Selected
    pay_decisions = [d for d in res.decisions if "Payment" in d.topic]
    assert pay_decisions
    assert pay_decisions[0].status == "Unresolved"

    # Vague phrases detected
    vague_terms = {v.phrase.lower() for v in res.vague_phrases}
    assert "modern" in vague_terms
    assert "minimal" in vague_terms

    # Every non-missing item with evidence must match a real substring of original_request
    for req in res.requirements:
        if req.classification == "Missing":
            assert req.evidence is None
        elif req.evidence:
            assert req.evidence.lower() in res.original_request.lower()


def test_sample_b_customer_portal():
    res = analyze_request(AnalyzeRequestInput(raw_request=SAMPLE_B_CUSTOMER_PORTAL), settings=OFFLINE_SETTINGS)
    req_by_name = {r.name: r for r in res.requirements}

    assert "Document Upload" in req_by_name
    assert "Status Updates & Tracking" in req_by_name
    assert "CRM Integration" in req_by_name
    assert "Dashboard" in req_by_name

    # Deadline & budget retained accurately
    assert req_by_name["Project Deadline"].classification == "Confirmed"
    assert "December 15, 2026" in req_by_name["Project Deadline"].description

    assert req_by_name["Project Budget"].classification == "Confirmed"
    assert "$25,000" in req_by_name["Project Budget"].description

    # Client responsibilities classified as Client Responsibilities (not Developer)
    client_reqs = [r for r in res.requirements if r.category == "Client Responsibilities"]
    assert client_reqs
    assert client_reqs[0].classification == "Confirmed"
    assert "branding assets" in (client_reqs[0].evidence or "").lower()

    # CRM provider remains unresolved
    crm_dec = [d for d in res.decisions if "CRM" in d.topic]
    assert crm_dec
    assert crm_dec[0].status == "Unresolved"


def test_edge_case_suggested_options_not_confirmed():
    text = (
        "Build an event ticketing app ASAP. Maybe use Stripe or Razorpay for payments. "
        "We could optionally add a dark mode later."
    )
    res = analyze_request(AnalyzeRequestInput(raw_request=text), settings=OFFLINE_SETTINGS)

    # Payment options must be Suggested, never Selected
    pay_dec = [d for d in res.decisions if "Payment" in d.topic]
    assert pay_dec
    assert pay_dec[0].status == "Suggested"
    assert pay_dec[0].selected_option is None

    # ASAP flagged as vague & deadline marked Unclear
    vague_terms = {v.phrase.lower() for v in res.vague_phrases}
    assert "asap" in vague_terms
    deadline = next(r for r in res.requirements if r.name == "Project Deadline")
    assert deadline.classification == "Unclear"


def test_case_a_notifications_confirmed_channel_unclear_options_suggested():
    raw = (
        "We need customers to receive updates. "
        "We are still discussing whether notifications should be sent by email or SMS."
    )
    res = analyze_request(AnalyzeRequestInput(raw_request=raw), settings=OFFLINE_SETTINGS)
    req_by_name = {r.name: r for r in res.requirements}

    # Customer notifications/updates capability is Confirmed, not marked unclear
    assert "Customer Updates" in req_by_name
    updates_req = req_by_name["Customer Updates"]
    assert updates_req.classification == "Confirmed"
    assert updates_req.evidence == "We need customers to receive updates."
    assert "Notifications" not in req_by_name  # No duplicate unclear notification item

    # Notification channel itself is Unclear
    assert "Notification Channel" in req_by_name
    chan_req = req_by_name["Notification Channel"]
    assert chan_req.classification == "Unclear"
    assert chan_req.evidence == "We are still discussing whether notifications should be sent by email or SMS."

    # Email and SMS are Suggested options, not Selected
    chan_dec = next(d for d in res.decisions if d.topic == "Notification Channel")
    assert chan_dec.status == "Suggested"
    assert chan_dec.selected_option is None
    assert set(chan_dec.mentioned_options) == {"Email", "SMS"}

    # Clarification question targets Notification Channel, not Customer Updates
    chan_q = next(q for q in res.questions if "notification channel" in q.question.lower())
    assert chan_req.id in chan_q.target_requirement_ids
    assert updates_req.id not in chan_q.target_requirement_ids
    assert chan_dec.id in chan_q.target_decision_ids


def test_case_b_approximate_budget_preserves_amount_and_usd():
    raw = "Build a customer portal with document uploads. The budget is approximately $25,000."
    res = analyze_request(AnalyzeRequestInput(raw_request=raw), settings=OFFLINE_SETTINGS)
    req_by_name = {r.name: r for r in res.requirements}

    budget_req = req_by_name["Project Budget"]
    assert budget_req.classification == "Unclear"
    assert "$25,000" in budget_req.description
    assert "USD" in budget_req.description
    assert "to be confirmed" in budget_req.description.lower()
    assert budget_req.evidence == "The budget is approximately $25,000."

    budget_sec = next(s for s in res.brief_sections if s.id == "sec-budget")
    assert "$25,000" in budget_sec.content
    assert "USD" in budget_sec.content
    assert budget_sec.status == "To be confirmed"


def test_case_c_user_groups_identify_customers_and_internal_admin_team():
    raw = (
        "Build a customer portal used by customers and an internal administration team. "
        "Customers can upload documents and track request status. "
        "The internal administration team manages customers and requests."
    )
    res = analyze_request(AnalyzeRequestInput(raw_request=raw), settings=OFFLINE_SETTINGS)
    req_by_name = {r.name: r for r in res.requirements}

    audience_req = req_by_name["Target Audience"]
    assert audience_req.classification == "Confirmed"
    assert "customers" in audience_req.description.lower()
    assert "internal administration team" in audience_req.description.lower()

    assert "User Role: Customers" in req_by_name
    assert req_by_name["User Role: Customers"].classification == "Confirmed"
    assert "User Role: Internal Administration Team" in req_by_name
    admin_role = req_by_name["User Role: Internal Administration Team"]
    assert admin_role.classification == "Confirmed"
    assert admin_role.evidence is not None
    assert admin_role.evidence.lower() in res.original_request.lower()


def test_case_d_distinct_requirements_not_merged():
    raw = (
        "Build a customer portal used by customers and an internal administration team. "
        "Customers need customer login, document uploads, request status tracking, and customer updates. "
        "The internal administration team needs an admin dashboard for customer management and request management."
    )
    res = analyze_request(AnalyzeRequestInput(raw_request=raw), settings=OFFLINE_SETTINGS)
    req_by_name = {r.name: r for r in res.requirements}

    expected_names = [
        "Customer Login",
        "Document Upload",
        "Request Status Tracking",
        "Customer Updates",
        "Admin Dashboard",
        "Customer Management",
        "Request Management",
    ]
    for name in expected_names:
        assert name in req_by_name, f"Expected distinct requirement '{name}' to be extracted"
        req = req_by_name[name]
        assert req.classification == "Confirmed"
        assert req.evidence is not None
        assert req.evidence.lower() in res.original_request.lower()

    # Should not lump plain feature lists into a vague workflow or generic duplicates
    assert "Core User Workflow" not in req_by_name
    assert "Dashboard" not in req_by_name
    assert "User Authentication" not in req_by_name


def test_case_d_natural_phrasing_distinct_requirements():
    raw = (
        "Create a customer portal used by customers and an internal administration team. "
        "Customers can log in, upload documents, track the status of their requests, and receive updates. "
        "The internal administration team needs an admin dashboard to manage customers and requests."
    )
    res = analyze_request(AnalyzeRequestInput(raw_request=raw), settings=OFFLINE_SETTINGS)
    req_by_name = {r.name: r for r in res.requirements}

    for name in (
        "Customer Login",
        "Document Upload",
        "Request Status Tracking",
        "Customer Updates",
        "Admin Dashboard",
        "Customer Management",
        "Request Management",
    ):
        assert name in req_by_name
        assert req_by_name[name].classification == "Confirmed"
        assert req_by_name[name].evidence is not None
        assert req_by_name[name].evidence.lower() in res.original_request.lower()


def test_request_status_progress_phrasings_produce_one_requirement():
    raw = (
        "Customers should be able to check request status, see progress, "
        "and follow the progress of submissions."
    )
    res = analyze_request(AnalyzeRequestInput(raw_request=raw), settings=OFFLINE_SETTINGS)
    matches = [r for r in res.requirements if r.name in ("Request Status Tracking", "Status Updates & Tracking")]

    assert len(matches) == 1
    assert matches[0].name == "Request Status Tracking"
    assert matches[0].classification == "Confirmed"
    assert matches[0].evidence == raw
    assert matches[0].evidence in res.original_request


def test_request_management_phrasings_do_not_duplicate_requirements():
    raw = (
        "Staff need to manage customers and their requests, oversee customer requests, "
        "and handle client submissions."
    )
    res = analyze_request(AnalyzeRequestInput(raw_request=raw), settings=OFFLINE_SETTINGS)
    req_by_name = {r.name: r for r in res.requirements}

    assert "Customer Management" in req_by_name
    assert "Request Management" in req_by_name
    request_management = req_by_name["Request Management"]
    assert request_management.classification == "Confirmed"
    assert request_management.evidence == raw
    assert request_management.evidence in res.original_request
    assert sum(r.name == "Request Management" for r in res.requirements) == 1


def test_admin_dashboard_is_not_duplicated_as_a_generic_page():
    admin_only = analyze_request(
        AnalyzeRequestInput(raw_request="We need an admin dashboard for staff."),
        settings=OFFLINE_SETTINGS,
    )
    admin_only_names = [req.name for req in admin_only.requirements]
    assert admin_only_names.count("Admin Dashboard") == 1
    assert "Pages & Screens" not in admin_only_names

    with_other_pages = analyze_request(
        AnalyzeRequestInput(
            raw_request="The portal should include Home and Contact pages, plus an admin dashboard."
        ),
        settings=OFFLINE_SETTINGS,
    )
    req_by_name = {req.name: req for req in with_other_pages.requirements}
    assert req_by_name["Pages & Screens"].description == "Requested pages/screens: Home, Contact."
    assert req_by_name["Admin Dashboard"].classification == "Confirmed"


def test_customer_portal_live_regression_requirements_and_clarifications():
    raw = (
        "Hi, we need a customer portal for our consulting business. Customers should be able to log in, "
        "upload documents, check the status of their requests and receive updates. We also want an admin "
        "dashboard where our internal administration team can manage customers and their requests. It "
        "would be great if the portal could connect with our existing CRM, but we haven't decided how "
        "that should work yet. The portal should have a clean, modern design and be easy for everyone "
        "to use. We need it to be secure and fast. Our team will provide the branding assets and sample "
        "documents. The budget is approximately $25,000. We would like to launch by December 15, 2026. "
        "We are still discussing whether customers should receive email notifications or SMS "
        "notifications. Please identify anything else we need to decide."
    )
    res = analyze_request(AnalyzeRequestInput(raw_request=raw), settings=OFFLINE_SETTINGS)
    req_by_name = {r.name: r for r in res.requirements}

    required_categories = {
        "Customer Login": "Functional Features",
        "Document Upload": "Functional Features",
        "Request Status Tracking": "Functional Features",
        "Customer Updates": "Functional Features",
        "Notifications": "Functional Features",
        "Notification Channel": "Functional Features",
        "Admin Dashboard": "Pages & Screens",
        "Customer Management": "Functional Features",
        "Request Management": "Functional Features",
        "CRM Integration": "Integrations",
        "Usability": "Design",
        "Security": "Technical",
        "Performance": "Technical",
    }
    for name, category in required_categories.items():
        assert name in req_by_name
        assert req_by_name[name].category == category
        assert req_by_name[name].evidence in raw
    assert len(res.brief_sections) == 16
    assert not any(name in req_by_name for name in ("Dashboard", "Status Updates & Tracking"))
    assert all(
        sum(req.name == name for req in res.requirements) == 1
        for name in required_categories
    )

    assert req_by_name["CRM Integration"].classification == "Unclear"
    assert req_by_name["Customer Updates"].classification == "Confirmed"
    assert req_by_name["Notifications"].classification == "Confirmed"
    assert req_by_name["Notification Channel"].classification == "Unclear"
    assert req_by_name["Usability"].classification == "Confirmed"
    assert req_by_name["Security"].classification == "Confirmed"
    assert req_by_name["Performance"].classification == "Confirmed"

    budget = req_by_name["Project Budget"]
    assert budget.classification == "Unclear"
    assert "approximate" in budget.description.lower()
    assert "fixed" not in budget.description.lower()
    assert "$25,000" in budget.description
    assert "December 15, 2026" in req_by_name["Project Deadline"].description

    question_texts = [question.question.lower() for question in res.questions]
    assert any("project or brand name" in question for question in question_texts)
    assert any("acceptance criteria" in question for question in question_texts)
    assert any("crm provider" in question and "workflows" in question for question in question_texts)
    assert any("notification channel" in question for question in question_texts)
    assert any("security or privacy requirements" in question for question in question_texts)
    assert any("performance expectations" in question for question in question_texts)
    assert not any("target launch date" in question for question in question_texts)


def test_additional_status_management_and_performance_paraphrases():
    raw = (
        "Applicants can check the status of their applications. Operations staff will oversee client "
        "submissions. The website should load quickly."
    )
    res = analyze_request(AnalyzeRequestInput(raw_request=raw), settings=OFFLINE_SETTINGS)
    req_by_name = {req.name: req for req in res.requirements}

    assert req_by_name["Request Status Tracking"].classification == "Confirmed"
    assert req_by_name["Request Status Tracking"].evidence == raw.split(". ")[0] + "."
    assert req_by_name["Request Management"].classification == "Confirmed"
    assert req_by_name["Request Management"].evidence == raw.split(". ")[1] + "."
    assert req_by_name["Performance"].classification == "Confirmed"
    assert req_by_name["Performance"].evidence == raw.split(". ")[2]


@pytest.mark.parametrize(
    ("raw", "name", "category", "section_id", "checklist_title"),
    [
        (
            "The portal should be easy for everyone to use.",
            "Usability",
            "Design",
            "sec-design",
            "Implement Usability",
        ),
        (
            "The portal should be straightforward for customers and staff.",
            "Usability",
            "Design",
            "sec-design",
            "Implement Usability",
        ),
        (
            "The portal must protect customer information.",
            "Security",
            "Technical",
            "sec-technical",
            "Implement Security",
        ),
        (
            "Keep uploaded documents confidential.",
            "Security",
            "Technical",
            "sec-technical",
            "Implement Security",
        ),
        (
            "Pages should load without long delays.",
            "Performance",
            "Technical",
            "sec-technical",
            "Implement Performance",
        ),
        (
            "The portal should respond quickly.",
            "Performance",
            "Technical",
            "sec-technical",
            "Implement Performance",
        ),
    ],
)
def test_quality_requirements_preserve_evidence_and_appear_in_brief_and_checklist(
    raw, name, category, section_id, checklist_title
):
    res = analyze_request(AnalyzeRequestInput(raw_request=raw), settings=OFFLINE_SETTINGS)
    req = next(r for r in res.requirements if r.name == name)

    assert req.category == category
    assert req.classification == "Confirmed"
    assert req.evidence == raw
    assert req.evidence in res.original_request

    section = next(s for s in res.brief_sections if s.id == section_id)
    assert name in section.content
    assert any(item.title == checklist_title and item.status == "Confirmed" for item in res.checklist)

    questions = [q for q in res.questions if name.lower() in q.question.lower()]
    assert len(questions) == 1
    assert questions[0].target_requirement_ids == [req.id]


@pytest.mark.parametrize(
    ("raw", "name", "category"),
    [
        ("Maybe the portal should be easy for everyone to use.", "Usability", "Design"),
        ("We might want to protect customer information.", "Security", "Technical"),
        ("The portal could respond quickly.", "Performance", "Technical"),
    ],
)
def test_tentative_quality_expectations_remain_unclear(raw, name, category):
    res = analyze_request(AnalyzeRequestInput(raw_request=raw), settings=OFFLINE_SETTINGS)
    req = next(r for r in res.requirements if r.name == name)

    assert req.category == category
    assert req.classification == "Unclear"
    assert req.evidence == raw
    assert req.evidence in res.original_request
    assert req.related_question_id is not None
