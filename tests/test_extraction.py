"""Tests for requirement extraction accuracy, evidence traceability, and edge cases."""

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
