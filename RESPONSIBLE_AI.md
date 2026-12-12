# Responsible AI & Security — BriefReady 2.0

BriefReady 2.0 is designed around trustworthy AI principles (NIST AI RMF) and secure web engineering practices (OWASP):

## 1. Evidence Traceability (No Fabricated Quotes)
- Every `Confirmed` or `Unclear` requirement extracted from the client's message is linked to a verbatim quote (`evidence`) from the original request.
- The backend runs a deterministic substring verification pass (`_verify_evidence_substring` in `app/analyzer.py`) against `original_request` on AI outputs. If a quoted phrase cannot be verified in the source text, the quote is removed and the item cannot stay `Confirmed`.
- `Missing` requirements never carry fabricated evidence.

## 2. No-Assumption Policy
- BriefReady distinguishes between **Confirmed** facts, **Unclear** statements, and **Missing** information.
- Options mentioned tentatively (e.g., `"maybe Stripe or Razorpay"`) are classified as `Suggested` or `Unclear`, never `Selected`.
- Unresolved sections in the generated project brief are explicitly labeled **To be confirmed** rather than filled with plausible AI guesses.

## 3. Provenance Separation & Human Oversight
- Original client wording (`original_request` and `evidence`) is never overwritten during clarification or editing.
- User-entered clarification answers are explicitly labeled `[User Clarification]` in the UI, Markdown, and PDF exports.
- Vague or non-substantive clarification answers (such as `"idk"`, `"tbd"`, or `"later"`) are flagged as insufficient and do **not** silently mark requirements as `Confirmed`.
- All generated briefs remain editable drafts subject to human review before sharing.

## 4. Honest Engine Transparency & Fallback Behaviour
- The UI status bar and exported documents explicitly state whether an analysis was produced by **Google Gemini** or the **Offline Rules-Based Engine**.
- Offline mode never claims to be generative AI.

## 5. Data Privacy & Secret Management
- `GEMINI_API_KEY` is stored exclusively in server environment variables (`.env` / host secrets) and never exposed to frontend JavaScript, `/api/health`, logs, or error messages.
- BriefReady 2.0 stores no client requests in a server-side database; state lives only for the active browser session (`sessionStorage`) and clears when the user starts a new request or closes the tab.
- All incoming payloads are validated strictly with Pydantic v2 (type, length, and format checks).
