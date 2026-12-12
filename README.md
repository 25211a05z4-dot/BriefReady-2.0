# BriefReady 2.0

**Evidence-Linked AI Project Brief & Requirement Clarification Studio**

BriefReady 2.0 transforms informal client project requests (emails, chat messages, or discovery notes) into structured, editable project briefs. Its core differentiator is **evidence traceability**: it separates what the client **Confirmed** from what is **Unclear** or **Missing**, quotes the original message verbatim, detects vague wording and open decisions, and guides users through an interactive clarification Q&A workflow before generating and exporting the final brief.

---

## Key Features

1. **Natural-Language Project Request Input**: Paste any informal request with optional project metadata, built-in sample requests (Urban Threads, Customer Portal, Vague Startup Pitch), character validation, and loading skeletons.
2. **Gemini AI Integration + Honest Offline Fallback (Round 3 Improvement 1)**: Uses Google's `google-genai` SDK with strict Pydantic JSON schema validation, server-side API key protection, and a deterministic rules-based fallback engine that runs automatically when no API key is configured or if the provider is unavailable.
3. **Confirmed / Unclear / Missing Classification & Accuracy Guards (Round 3 Improvement 2)**: Extracts separate requested actions, including request-status tracking and customer/request management, as well as usability, security, and performance expectations. Preserves evidence and budget qualifiers such as approximate amounts and currency instead of presenting them as fixed.
4. **Interactive Evidence Traceability**: Click any requirement quote or vague term to highlight and scroll directly to the exact substring in the Original Client Request pane.
5. **Vague Language & Decision Detection**: Flags subjective words (`modern`, `minimal`, `ASAP`, `quickly`, `secure`, etc.) and distinguishes `Selected`, `Suggested`, and `Unresolved` decisions.
6. **Interactive Clarification Workflow (Round 3 Improvement 3)**: Prioritised High/Medium/Low questions with answer inputs that validate detail sufficiency, reclassify requirements, preserve original client evidence, distinguish `[User Clarification]` answers, and regenerate the brief and checklist.
7. **16-Section Editable Project Brief**: All unresolved items remain explicitly marked **To be confirmed**; every section supports inline editing.
8. **Interactive Deliverables Checklist**: Separates Confirmed & Clarified deliverables from Pending Client Confirmation items, supports completion checkboxes and custom tasks.
9. **Copy & Export**: One-click clipboard copy for Brief, Questions, and Checklist, plus downloadable **PDF**, **Markdown (`.md`)**, and **JSON** reflecting your latest edits.

---

## Technology Stack

- **Backend**: Python 3.14+, Starlette (ASGI), Uvicorn, Pydantic v2
- **AI Integration**: `google-genai` (Google Gemini API, structured JSON output) + deterministic rules-based offline engine
- **PDF Export**: ReportLab (with Unicode font support and safe symbol fallback)
- **Frontend**: Responsive HTML5, modern CSS (Light & Dark themes, `prefers-reduced-motion` support), Vanilla ES6+ JavaScript (zero build step)
- **Testing**: `pytest` + Starlette `TestClient` (`httpx`)

---

## Requirements & Installation

1. Clone the repository and open the project directory:
   ```bash
   cd BriefReady-2.0
   ```
2. (Recommended) Create and activate a virtual environment:
   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .venv\Scripts\Activate.ps1
   # macOS / Linux:
   source .venv/bin/activate
   ```
3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

---

## Environment Configuration

Copy `.env.example` to `.env`:

```bash
cp .env.example .env
```

Environment variables:
- `GEMINI_API_KEY`: Your Google AI Studio / Gemini API key (optional—leave empty to use Offline Rules-Based Mode).
- `GEMINI_MODEL`: Default `gemini-2.5-flash`.
- `APP_HOST`: Default `127.0.0.1`.
- `APP_PORT`: Default `8000`.

> **Security Note**: `GEMINI_API_KEY` is read strictly on the Python server and is never sent to the browser, logged, or included in error messages.

---

## Running Locally

Start the application server:

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
```
Or simply:
```bash
python -m app
```

Open `http://127.0.0.1:8000` in your browser.

### How Gemini Mode vs. Offline Mode Works
- **Gemini AI Mode**: Active when `GEMINI_API_KEY` is configured and *Force Offline Rules-Based Analysis* is unchecked. Every AI quote is still verified server-side against the original client text.
- **Offline Rules-Based Mode**: Active automatically when no `GEMINI_API_KEY` is set, when the user toggles offline mode, or as an automatic fallback if the Gemini API returns an error or invalid response. The UI banner always displays honestly which engine generated the current results.

---

## Running Tests

```bash
python -m pytest -v
```

---

## Deployment Instructions

BriefReady 2.0 has no database dependency and no frontend build step, making deployment straightforward on platforms like **Render**, **Railway**, **Fly.io**, or any Python WSGI/ASGI host:

1. Build command: `pip install -r requirements.txt`
2. Start command (also included in `Procfile`):
   ```bash
   uvicorn app.main:app --host 0.0.0.0 --port $PORT
   ```
3. Set `GEMINI_API_KEY` in the platform's secret environment variables (or omit it to run in Offline Mode).

---

## Known Limitations

- **Session-only persistence**: By design (to avoid storing client requests permanently), analysis state is kept in browser `sessionStorage` and client-server request payloads rather than a server database. Closing the browser tab ends the session unless exported.
- **Offline NLP boundaries**: Offline rules-based extraction handles common patterns, dates, currencies, pages, client responsibilities, and integrations accurately, while highly unconventional phrasing benefits from Gemini AI mode.
- **No external PM integrations**: Jira/Trello/Linear exports are out of scope for the current release (see `ROUND3_ROADMAP.md`).
