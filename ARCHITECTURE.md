# Architecture — BriefReady 2.0

## High-Level Overview

BriefReady 2.0 uses a lightweight, two-tier architecture:
1. **Python / Starlette Backend (`app/`)**: Serves static frontend assets and exposes stateless JSON/file REST endpoints for analysis, clarification reprocessing, brief updates, and document exports.
2. **Zero-Build Responsive Frontend (`static/`)**: Single-page workspace built with semantic HTML5, CSS design-system variables (light/dark themes), and modular Vanilla ES6+ JavaScript.

```
[ Browser SPA (static/) ]
        |  POST /api/analyze, /api/clarify, /api/brief/update, /api/export
        v
[ Starlette ASGI Server (app/main.py) ]
        |
        +---> [ Input Validation (app/models.py - Pydantic v2) ]
        |
        +---> [ Analyzer Orchestrator (app/analyzer.py) ]
        |         |-- (if GEMINI_API_KEY set) --> [ Gemini Client (app/gemini_client.py) ]
        |         |-- (fallback / offline)    --> [ Offline Rules Engine (app/offline_engine.py) ]
        |         +-- Evidence Substring Guard & Deterministic Accuracy Checks
        |
        +---> [ Clarification Processor (app/clarifier.py) ]
        +---> [ 16-Section Brief & Checklist Builder (app/brief_builder.py) ]
        +---> [ ReportLab PDF & Markdown Exporter (app/exporter.py) ]
```

---

## Backend Structure

- `app/config.py`: Loads `.env` safely via `python-dotenv` and exposes typed `Settings`.
- `app/models.py`: Defines strict Pydantic v2 models (`AnalyzeRequestInput`, `AIExtractionPayload`, `RequirementItem`, `VaguePhraseItem`, `DecisionItem`, `ClarificationQuestion`, `BriefSection`, `ChecklistItem`, `AnalysisResult`).
- `app/gemini_client.py`: Calls `google-genai` using `response_mime_type="application/json"` and `response_schema=AIExtractionPayload`. Catches authentication, quota, network, and parsing errors cleanly without leaking credentials.
- `app/offline_engine.py`: Deterministic NLP/regex extraction covering project name, purpose, audience, pages, features, workflows, design colors/responsiveness, budgets (with original currency symbols), deadlines, client vs. developer responsibilities, vague terms, decisions, and prioritised questions.
- `app/analyzer.py`: Coordinates Gemini vs. offline mode, verifies that every `evidence` quote actually exists in `original_request` (downgrading unverifiable claims rather than showing hallucinated quotes), prevents tentative options (`"maybe Stripe or Razorpay"`) from being marked `Selected`, and triggers `brief_builder`.
- `app/clarifier.py`: Evaluates user answers (`is_answer_sufficient`), rejects vague answers like `"idk"` or `"tbd"` from silently confirming items, updates linked requirements and decisions while preserving original quotes, and regenerates the brief and checklist.
- `app/brief_builder.py`: Builds all 16 structured brief sections (defaulting unresolved sections to **To be confirmed**) and separates confirmed/clarified deliverables from pending confirmations in the checklist.
- `app/exporter.py`: Formats Markdown and builds styled A4 PDFs using `reportlab` with Unicode font detection (`Segoe UI` / `Arial` / `DejaVuSans`) and safe fallbacks.
- `app/main.py`: Starlette routes (`/`, `/api/health`, `/api/analyze`, `/api/clarify`, `/api/brief/update`, `/api/export`, `/static`).

---

## Frontend Structure

- `static/index.html`: Accessible semantic layout with hero overview, 5-step workspace navigation, split-pane evidence viewer, clarification Q&A workspace, brief editor, and checklist.
- `static/styles.css`: Cohesive CSS custom properties for light & dark themes, responsive grid breakpoints (desktop, laptop, tablet, mobile), focus rings, skeleton loaders, and `prefers-reduced-motion` support.
- `static/app.js`: Manages workspace state, `sessionStorage` recovery across refreshes, interactive quote highlighting inside the original client request, inline brief editing, checklist interaction, clipboard copy, and binary PDF/Markdown downloads.

---

## Data Flow

1. User submits `raw_request` (+ optional `context`) to `POST /api/analyze`.
2. Backend validates input (15–25,000 chars), runs Gemini or Offline extraction, verifies evidence substrings, and returns `AnalysisResult`.
3. User reviews classifications & interactive evidence, then enters answers in **Clarify Gaps** and submits to `POST /api/clarify`.
4. Backend re-evaluates sufficiency, updates affected items with `[User Clarification]` provenance, preserves original quotes, and regenerates the 16-section brief and checklist.
5. User edits brief sections or checks off checklist tasks (`POST /api/brief/update`) and exports the exact latest state via `POST /api/export`.
