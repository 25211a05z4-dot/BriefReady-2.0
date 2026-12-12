"""Tests for interactive clarification workflow (Round 3 Improvement 3)."""

from app.analyzer import analyze_request
from app.clarifier import apply_clarifications
from app.config import Settings
from app.models import AnalyzeRequestInput, ClarificationAnswerItem

OFFLINE_SETTINGS = Settings(
    gemini_api_key="",
    gemini_model="gemini-2.5-flash",
    app_host="127.0.0.1",
    app_port=8000,
    max_request_chars=25000,
)


def test_clarification_updates_requirement_and_preserves_original_evidence():
    raw = (
        "Build a modern website quickly for booking fitness classes. "
        "Customers should be able to place online orders for passes."
    )
    res = analyze_request(AnalyzeRequestInput(raw_request=raw), settings=OFFLINE_SETTINGS)

    deadline_q = next(q for q in res.questions if "deadline" in q.question.lower() or "date" in q.question.lower() or "quickly" in q.question.lower())
    pay_q = next(q for q in res.questions if "payment" in q.question.lower())

    updated = apply_clarifications(
        res,
        [
            ClarificationAnswerItem(question_id=deadline_q.id, answer="Launch by March 30, 2027"),
            ClarificationAnswerItem(question_id=pay_q.id, answer="Razorpay (UPI and cards)"),
        ],
    )

    # Original request text stays 100% intact
    assert updated.original_request == raw

    # Payment decision becomes Selected
    pay_dec = next(d for d in updated.decisions if "Payment" in d.topic)
    assert pay_dec.status == "Selected"
    assert pay_dec.selected_option == "Razorpay (UPI and cards)"
    assert pay_dec.clarified_by_user is True

    # Linked deadline requirement becomes Confirmed via user clarification while keeping original evidence
    deadline_req = next(r for r in updated.requirements if r.name == "Project Deadline")
    assert deadline_req.classification == "Confirmed"
    assert deadline_req.clarified_by_user is True
    assert deadline_req.clarification_answer == "Launch by March 30, 2027"
    assert deadline_req.evidence is not None  # Original 'quickly' sentence preserved

    # Brief reflects User Clarification
    timeline_sec = next(s for s in updated.brief_sections if s.id == "sec-timeline")
    assert "User Clarification" in timeline_sec.content
    assert "March 30, 2027" in timeline_sec.content


def test_vague_answer_does_not_mark_requirement_confirmed():
    raw = "Create an online store with shopping cart and checkout."
    res = analyze_request(AnalyzeRequestInput(raw_request=raw), settings=OFFLINE_SETTINGS)
    budget_q = next(q for q in res.questions if "budget" in q.question.lower())

    updated = apply_clarifications(
        res,
        [ClarificationAnswerItem(question_id=budget_q.id, answer="idk")],
    )

    q_after = next(q for q in updated.questions if q.id == budget_q.id)
    assert q_after.answer_status == "answered_insufficient"

    budget_req = next(r for r in updated.requirements if r.name == "Project Budget")
    assert budget_req.classification == "Missing"
    assert budget_req.clarified_by_user is False


def test_clearing_answer_reverts_classification():
    raw = "Create an online store with shopping cart and checkout."
    res = analyze_request(AnalyzeRequestInput(raw_request=raw), settings=OFFLINE_SETTINGS)
    budget_q = next(q for q in res.questions if "budget" in q.question.lower())

    step1 = apply_clarifications(res, [ClarificationAnswerItem(question_id=budget_q.id, answer="$5,000 USD")])
    assert next(r for r in step1.requirements if r.name == "Project Budget").classification == "Confirmed"

    step2 = apply_clarifications(step1, [ClarificationAnswerItem(question_id=budget_q.id, answer="")])
    budget_after = next(r for r in step2.requirements if r.name == "Project Budget")
    assert budget_after.classification == "Missing"
    assert budget_after.clarified_by_user is False
