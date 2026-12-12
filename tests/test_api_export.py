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
