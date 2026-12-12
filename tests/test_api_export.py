"""End-to-end Starlette API and export tests (PDF, Markdown, JSON)."""

from starlette.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_homepage_and_health():
    r_home = client.get("/")
    assert r_home.status_code == 200
    assert "BriefReady" in r_home.text

    r_css = client.get("/static/styles.css")
    assert r_css.status_code == 200
    assert "--primary" in r_css.text

    r_js = client.get("/static/app.js")
    assert r_js.status_code == 200
    assert "/api/analyze" in r_js.text

    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    data = r_health.json()
    assert data["status"] == "ok"
    assert "gemini_api_key" not in data


def test_validation_error_on_empty_api_analyze():
    r = client.post("/api/analyze", json={"raw_request": ""})
    assert r.status_code == 422
    assert "error" in r.json()


def test_full_end_to_end_workflow_and_exports():
    sample = (
        "Create an online clothing store called Urban Threads. "
        "It should have Home, Shop, About Us and Contact pages. "
        "Our budget is ₹40,000."
    )
    r_analyze = client.post("/api/analyze", json={"raw_request": sample, "prefer_offline": True})
    assert r_analyze.status_code == 200
    analysis = r_analyze.json()
    assert len(analysis["brief_sections"]) == 16

    # Clarify first question
    q_id = analysis["questions"][0]["id"]
    r_clarify = client.post(
        "/api/clarify",
        json={"analysis": analysis, "answers": [{"question_id": q_id, "answer": "Razorpay with UPI"}]},
    )
    assert r_clarify.status_code == 200
    clarified = r_clarify.json()

    # Edit overview section manually
    clarified["brief_sections"][0]["content"] += "\n- Custom editorial note for launch."
    clarified["brief_sections"][0]["is_edited"] = True
    r_update = client.post(
        "/api/brief/update",
        json={"analysis": clarified, "brief_sections": clarified["brief_sections"]},
    )
    assert r_update.status_code == 200
    updated = r_update.json()

    # Markdown export reflects latest edited content
    r_md = client.post("/api/export", json={"analysis": updated, "format": "markdown"})
    assert r_md.status_code == 200
    assert "Custom editorial note for launch." in r_md.text
    assert "Razorpay with UPI" in r_md.text

    # PDF export produces valid PDF bytes
    r_pdf = client.post("/api/export", json={"analysis": updated, "format": "pdf"})
    assert r_pdf.status_code == 200
    assert r_pdf.headers["content-type"] == "application/pdf"
    assert r_pdf.content.startswith(b"%PDF-")
    assert len(r_pdf.content) > 1000


def test_customer_portal_regression_through_analyze_api():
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
    response = client.post(
        "/api/analyze",
        json={"raw_request": raw, "prefer_offline": True},
    )

    assert response.status_code == 200
    result = response.json()
    assert len(result["brief_sections"]) == 16
    requirements = result["requirements"]
    by_name = {item["name"]: item for item in requirements}
    for name in (
        "Customer Login",
        "Document Upload",
        "Request Status Tracking",
        "Customer Updates",
        "Notifications",
        "Notification Channel",
        "Admin Dashboard",
        "Customer Management",
        "Request Management",
        "CRM Integration",
        "Usability",
        "Security",
        "Performance",
    ):
        assert name in by_name
        assert by_name[name]["evidence"] in raw
        assert sum(item["name"] == name for item in requirements) == 1

    assert by_name["CRM Integration"]["classification"] == "Unclear"
    assert by_name["Customer Updates"]["classification"] == "Confirmed"
    assert by_name["Notifications"]["classification"] == "Confirmed"
    assert by_name["Notification Channel"]["classification"] == "Unclear"
    assert not any(
        item["name"] == "Pages & Screens"
        and "admin dashboard" in item["description"].lower()
        for item in requirements
    )
    assert "approximate" in by_name["Project Budget"]["description"].lower()
    assert "fixed" not in by_name["Project Budget"]["description"].lower()
    assert "December 15, 2026" in by_name["Project Deadline"]["description"]

    questions = [item["question"].lower() for item in result["questions"]]
    assert any("project or brand name" in question for question in questions)
    assert any("acceptance criteria" in question for question in questions)
    assert any("crm provider" in question for question in questions)
    assert any("notification channel" in question for question in questions)
    assert any("security or privacy requirements" in question for question in questions)
    assert any("performance expectations" in question for question in questions)
    assert not any("target launch date" in question for question in questions)
