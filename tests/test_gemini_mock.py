"""Tests for Gemini AI integration, schema validation, evidence verification, and fallback."""

from types import SimpleNamespace

from app.analyzer import analyze_request
from app.config import Settings
from app.models import (
    AIExtractedDecision,
    AIExtractedRequirement,
    AIExtractionPayload,
    AnalyzeRequestInput,
)

KEYED_SETTINGS = Settings(
    gemini_api_key="AIzaFakeTestKeyNeverLogged",
    gemini_model="gemini-2.5-flash",
    app_host="127.0.0.1",
    app_port=8000,
    max_request_chars=25000,
)


class _FakeModels:
    def __init__(self, result_or_exc):
        self._item = result_or_exc

    def generate_content(self, **kwargs):
        if isinstance(self._item, Exception):
            raise self._item
        return self._item


class _FakeClient:
    def __init__(self, result_or_exc):
        self.models = _FakeModels(result_or_exc)


def test_gemini_valid_response_and_hallucinated_quote_guard():
    raw = "Build a booking portal called FitSlot with a dashboard. Budget is $8,000."
    fake_payload = AIExtractionPayload(
        project_name="FitSlot",
        project_purpose="Booking portal with dashboard",
        target_audience="To be confirmed",
        requirements=[
            AIExtractedRequirement(
                name="Dashboard",
                category="Pages & Screens",
                description="Includes a dashboard.",
                classification="Confirmed",
                evidence="with a dashboard",
                explanation="Explicitly requested.",
            ),
            AIExtractedRequirement(
                name="Hallucinated Feature",
                category="Functional Features",
                description="AI claimed SMS alerts.",
                classification="Confirmed",
                evidence="must send SMS alerts daily",  # NOT in raw!
                explanation="Test guard.",
            ),
        ],
    )
    fake_client = _FakeClient(SimpleNamespace(parsed=fake_payload, text="{}"))
    res = analyze_request(
        AnalyzeRequestInput(raw_request=raw),
        settings=KEYED_SETTINGS,
        gemini_client_override=fake_client,
    )
    assert res.mode == "gemini"
    assert res.model_name == "gemini-2.5-flash"

    # Real quote kept Confirmed
    dash = next(r for r in res.requirements if r.name == "Dashboard")
    assert dash.classification == "Confirmed"
    assert dash.evidence == "with a dashboard"

    # Unverified quote downgraded to Unclear with evidence cleared
    hallucinated = next(r for r in res.requirements if r.name == "Hallucinated Feature")
    assert hallucinated.classification == "Unclear"
    assert hallucinated.evidence is None

    # Deterministic guard preserved Budget ($8,000) even though mock omitted it
    budget = next(r for r in res.requirements if r.name == "Project Budget")
    assert "$8,000" in budget.description


def test_gemini_error_falls_back_safely_without_leaking_key(caplog):
    raw = "Build an inventory app with barcode scanning and reports. Budget is ₹50,000."
    fake_client = _FakeClient(RuntimeError("401 API_KEY invalid AIzaFakeTestKeyNeverLogged"))

    with caplog.at_level("WARNING"):
        res = analyze_request(
            AnalyzeRequestInput(raw_request=raw),
            settings=KEYED_SETTINGS,
            gemini_client_override=fake_client,
        )
    assert res.mode == "offline"
    assert "authentication failed" in res.mode_reason.lower()
    assert "AIzaFakeTestKeyNeverLogged" not in res.mode_reason
    assert all("AIzaFakeTestKeyNeverLogged" not in w for w in res.warnings)
    assert "AIzaFakeTestKeyNeverLogged" not in caplog.text


def test_gemini_403_billing_error_distinguished_from_invalid_key():
    class _Fake403BillingError(Exception):
        code = 403
        status = "PERMISSION_DENIED"

    err = _Fake403BillingError(
        "403 PERMISSION_DENIED. {'error': {'code': 403, 'message': "
        "'The Gemini API free tier is not available for this project. "
        "To use the Gemini API, please set up billing to upgrade to the paid tier.'}}"
    )
    raw = "Build a client onboarding portal with status tracking and dashboard."
    res = analyze_request(
        AnalyzeRequestInput(raw_request=raw),
        settings=KEYED_SETTINGS,
        gemini_client_override=_FakeClient(err),
    )
    assert res.mode == "offline"
    assert "403 PERMISSION_DENIED" in res.mode_reason
    assert "free-tier access or requires billing" in res.mode_reason
    assert "authentication failed" not in res.mode_reason.lower()


def test_gemini_403_generic_permission_error_distinguished_from_billing():
    class _Fake403PermError(Exception):
        code = 403
        status = "PERMISSION_DENIED"

    err = _Fake403PermError("403 PERMISSION_DENIED: Caller does not have permission (referer restriction).")
    raw = "Build a client onboarding portal with status tracking and dashboard."
    res = analyze_request(
        AnalyzeRequestInput(raw_request=raw),
        settings=KEYED_SETTINGS,
        gemini_client_override=_FakeClient(err),
    )
    assert res.mode == "offline"
    assert "permission denied (403)" in res.mode_reason.lower()
    assert "free-tier access" not in res.mode_reason.lower()


def test_gemini_malformed_json_falls_back_to_offline():
    raw = "Build a school attendance portal with parent login and reports."
    fake_client = _FakeClient(SimpleNamespace(parsed=None, text="{bad json"))

    res = analyze_request(
        AnalyzeRequestInput(raw_request=raw),
        settings=KEYED_SETTINGS,
        gemini_client_override=fake_client,
    )
    assert res.mode == "offline"
    assert len(res.brief_sections) == 16


def test_gemini_accuracy_guards_protect_approximate_budget_channel_and_internal_users():
    raw = (
        "Build a customer portal used by customers and an internal administration team. "
        "We need customers to receive updates. "
        "We are still discussing whether notifications should be sent by email or SMS. "
        "The budget is approximately $25,000."
    )
    fake_payload = AIExtractionPayload(
        project_name="To be confirmed",
        project_purpose="Customer portal",
        target_audience="Customers",
        requirements=[
            AIExtractedRequirement(
                name="Customer Updates",
                category="Functional Features",
                description="Customers receive updates.",
                classification="Confirmed",
                evidence="We need customers to receive updates.",
                explanation="Explicitly requested.",
            ),
            # Simulate AI wrongly discarding approximate budget as Missing
            AIExtractedRequirement(
                name="Project Budget",
                category="Budget",
                description="Final approved budget is not confirmed.",
                classification="Missing",
                evidence=None,
                explanation="Budget is approximate.",
            ),
        ],
        decisions=[
            # Simulate AI wrongly marking a channel under discussion as Selected
            AIExtractedDecision(
                topic="Notification Channel",
                status="Selected",
                selected_option="Email",
                mentioned_options=["Email", "SMS"],
                evidence="We are still discussing whether notifications should be sent by email or SMS.",
                explanation="Picked email.",
            ),
        ],
    )
    fake_client = _FakeClient(SimpleNamespace(parsed=fake_payload, text="{}"))
    res = analyze_request(
        AnalyzeRequestInput(raw_request=raw),
        settings=KEYED_SETTINGS,
        gemini_client_override=fake_client,
    )
    assert res.mode == "gemini"

    # Approximate $25,000 USD budget preserved as Unclear (not discarded)
    budget = next(r for r in res.requirements if r.category == "Budget")
    assert budget.classification == "Unclear"
    assert "$25,000" in budget.description
    assert "USD" in budget.description

    # Notification channel downgraded from Selected to Suggested
    chan_dec = next(d for d in res.decisions if d.topic == "Notification Channel")
    assert chan_dec.status == "Suggested"
    assert chan_dec.selected_option is None

    # Internal administration team preserved by guard
    assert any("internal administration team" in r.name.lower() or "internal administration team" in r.description.lower() for r in res.requirements)


def test_gemini_accuracy_guard_preserves_new_requirement_extractions():
    raw = (
        "Customers should be able to log in, upload documents, check the status of their requests "
        "and receive updates. Our internal administration team wants an admin dashboard to manage "
        "customers and requests. The portal could connect with our existing CRM, but we have not "
        "decided how it should work. Customers should receive email notifications or SMS "
        "notifications. The portal should be easy for everyone to use, secure, and fast. "
        "The budget is approximately $25,000. We would like to launch by December 15, 2026."
    )
    fake_payload = AIExtractionPayload()
    res = analyze_request(
        AnalyzeRequestInput(raw_request=raw),
        settings=KEYED_SETTINGS,
        gemini_client_override=_FakeClient(
            SimpleNamespace(parsed=fake_payload, text="{}")
        ),
    )
    req_by_name = {req.name: req for req in res.requirements}

    expected_categories = {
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
    for name, category in expected_categories.items():
        req = req_by_name[name]
        assert req.category == category
        assert req.classification == ("Unclear" if name in ("CRM Integration", "Notification Channel") else "Confirmed")
        assert req.evidence
        assert req.evidence in raw

    assert req_by_name["Project Budget"].classification == "Unclear"
    assert "approximate" in req_by_name["Project Budget"].description.lower()
    assert "fixed" not in req_by_name["Project Budget"].description.lower()
    assert "December 15, 2026" in req_by_name["Project Deadline"].description
    for topic in ("CRM provider", "notification channel", "usability", "security", "performance", "acceptance criteria"):
        assert sum(topic.lower() in q.question.lower() for q in res.questions) == 1
