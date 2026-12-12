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
