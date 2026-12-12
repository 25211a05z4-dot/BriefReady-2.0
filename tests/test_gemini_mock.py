"""Tests for Gemini AI integration, schema validation, evidence verification, and fallback."""

from types import SimpleNamespace

from app.analyzer import analyze_request
from app.config import Settings
from app.models import (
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
