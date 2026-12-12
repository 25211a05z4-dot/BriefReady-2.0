# Testing Documentation — BriefReady 2.0

## Automated Test Suite (`pytest`)

Run the full automated test suite with:

```bash
python -m pytest -v
```

### Test Coverage Summary

| Test File | Scope Covered |
| --- | --- |
| `tests/test_validation.py` | Empty request rejection, minimum length (<15 chars), max length (>25,000 chars), optional metadata remaining optional. |
| `tests/test_extraction.py` | Sample A (*Urban Threads*): project name, pages, catalog/cart/ordering, color palette, `₹40,000` budget retention, vague words (`modern`, `minimal`), unresolved payment gateway, verbatim evidence check. Sample B (*Customer Portal*): features, CRM integration, `December 15, 2026` deadline, `$25,000` budget, client responsibilities separated from developer duties, unresolved CRM provider. Edge case: `"maybe Stripe or Razorpay"` kept `Suggested`, `"ASAP"` kept `Unclear`. |
| `tests/test_clarification.py` | Interactive clarification workflow: concrete answers reclassify items to `Confirmed`, mark decisions `Selected`, preserve original request & evidence, and update brief; vague answers (`"idk"`) do not silently confirm items; clearing an answer reverts classification cleanly. |
| `tests/test_gemini_mock.py` | Valid Gemini structured JSON handling, server-side hallucinated quote downgrade guard, safe fallback on provider errors without leaking `GEMINI_API_KEY`, fallback on malformed JSON. |
| `tests/test_api_export.py` | End-to-end Starlette `TestClient` API flow: `GET /`, `GET /api/health` (no secret leakage), `422` validation JSON response, `POST /api/analyze` -> `/api/clarify` -> `/api/brief/update` -> `/api/export` (verifying edited Markdown & `%PDF-` binary PDF output). |

### Latest Observed Automated Test Run

- Command: `python -m pytest -v`
- Result: **16 passed, 0 failed** (run after final backend edits).

### Manual & Live Server Verification Checklist

1. Empty input submission displays friendly inline validation message without crashing.
2. Sample A (*Urban Threads*) and Sample B (*Customer Portal*) populate all 5 workspace tabs cleanly.
3. Clicking an evidence quote in **Analysis & Evidence** highlights and scrolls to the matching substring in the **Original Client Request** pane.
4. Entering answers in **Clarify Gaps** and clicking **Apply Answers & Update Brief** updates requirement counts, brief sections, and checklist items.
5. Inline editing in **Brief Editor** persists into **Copy Brief**, **Download .md**, and **Export PDF**.
6. Toggling Light/Dark theme and resizing to mobile widths preserves readable layouts and navigation.
