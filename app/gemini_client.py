"""Secure Google Gemini API integration for structured requirement extraction.

Uses the official google-genai SDK, enforces strict JSON schema validation,
and never exposes API keys or internal stack traces.
"""

from __future__ import annotations

import json
import logging
from typing import Optional
from google import genai
from google.genai import types
from pydantic import ValidationError

from app.config import Settings
from app.models import AIExtractionPayload, ProjectContextInput

logger = logging.getLogger(__name__)


class GeminiUnavailableError(Exception):
    """Raised cleanly when Gemini cannot be used and offline fallback should run."""


SYSTEM_INSTRUCTION = """You are BriefReady 2.0, an evidence-linked requirement analyst.
Your job is to inspect an informal client project request and extract ONLY what is genuinely supported by the text, while clearly identifying what is unclear and what is missing.

STRICT RULES — NEVER VIOLATE THESE:
1. NEVER invent, guess, or assume unstated requirements, features, deadlines, budgets, or technology choices.
2. NEVER classify a suggested or optional item ("maybe", "could use", "optionally", "A or B") as Confirmed or Selected. Mark suggested options as Unclear / Suggested.
3. Every Confirmed or Unclear requirement MUST include a verbatim quote from the original request in `evidence`. Copy exact wording from the input.
4. Every Missing requirement MUST have `evidence: null`. Never fabricate quotes.
5. Preserve exact currency symbols and values for budgets (e.g. "₹40,000", "$25,000").
6. Preserve exact stated deadlines (e.g. "December 15, 2026").
7. Keep Client Responsibilities / Client-Provided Materials strictly separate from Developer Responsibilities.
8. Flag vague/subjective terms (modern, simple, minimal, user-friendly, attractive, fast, secure, professional, advanced, easy to use, ASAP, quickly, etc.).
9. Detect unresolved project decisions (payment gateway, CRM provider, authentication method, hosting provider, content ownership, approval process, etc.) and distinguish Selected vs Suggested vs Unresolved.
10. Generate specific, non-repetitive, prioritised clarification questions (High, Medium, Low) with why_it_matters.
11. Cover relevant categories: Project Overview, Target Audience, Pages & Screens, Functional Features, User Roles, Workflows, Design, Technical, Integrations, Budget, Timeline, Constraints, Client Materials, Client Responsibilities, Developer Responsibilities, Deliverables, Acceptance Criteria.
"""


def _build_user_prompt(raw_request: str, context: ProjectContextInput) -> str:
    parts = ["CLIENT PROJECT REQUEST (use verbatim quotes from this text for evidence):", f'"""\n{raw_request}\n"""']
    ctx_lines = []
    if context.project_title:
        ctx_lines.append(f"- User-noted Project Title: {context.project_title}")
    if context.client_name:
        ctx_lines.append(f"- User-noted Client Name: {context.client_name}")
    if context.project_type:
        ctx_lines.append(f"- User-noted Project Type: {context.project_type}")
    if context.notes:
        ctx_lines.append(f"- Additional User Notes: {context.notes}")
    if ctx_lines:
        parts.append(
            "OPTIONAL USER CONTEXT (do NOT cite this as client wording; keep distinguishable from client request):\n"
            + "\n".join(ctx_lines)
        )
    parts.append(
        "Extract structured requirements, vague phrases, project decisions, and prioritised clarification questions in JSON."
    )
    return "\n\n".join(parts)


def _classify_gemini_error(exc: Exception, model_name: str) -> str:
    """Map provider exceptions to safe, accurate user-facing reasons without leaking secrets."""
    code = getattr(exc, "code", None)
    status = str(getattr(exc, "status", "") or "").upper()
    msg = str(exc).lower()

    # Log only safe metadata (never the API key or raw exception payload).
    logger.warning(
        "Gemini API call failed (exc=%s, code=%s, status=%s); falling back to offline mode.",
        type(exc).__name__,
        code,
        status or "N/A",
    )

    is_403 = code == 403 or status == "PERMISSION_DENIED" or "403" in msg or "permission_denied" in msg
    if is_403:
        if any(term in msg for term in ("free tier", "billing", "paid tier", "project-unavailable")):
            return (
                "Gemini API access denied (403 PERMISSION_DENIED): Google's project does not currently "
                "have free-tier access or requires billing. Using offline rules-based analysis instead."
            )
        return (
            "Gemini API permission denied (403): Check API key restrictions or project permissions "
            "in Google AI Studio. Using offline rules-based analysis instead."
        )

    if (
        code == 401
        or status == "UNAUTHENTICATED"
        or "401" in msg
        or "unauthenticated" in msg
        or "api_key" in msg
        or "api key" in msg
    ):
        return (
            "Gemini API authentication failed: Invalid or rejected GEMINI_API_KEY. "
            "Using offline rules-based analysis instead."
        )

    if code == 404 or status == "NOT_FOUND" or "404" in msg or "not found" in msg or "model" in msg:
        return f"Configured Gemini model '{model_name}' is unavailable. Using offline rules-based analysis instead."

    if code == 429 or status == "RESOURCE_EXHAUSTED" or "429" in msg or "quota" in msg or "rate" in msg:
        return "Gemini API rate limit or quota reached; using offline rules-based analysis instead."

    return "Unable to reach Gemini API right now; using offline rules-based analysis instead."


def extract_with_gemini(
    raw_request: str,
    context: ProjectContextInput,
    settings: Settings,
    client_override: Optional[object] = None,
) -> tuple[AIExtractionPayload, str]:
    """Call Gemini API and return validated AIExtractionPayload + model name used.

    Raises GeminiUnavailableError on missing credentials, network/provider issues,
    or invalid JSON responses so the caller can fall back cleanly.
    """
    if client_override is None and not settings.has_gemini_key:
        raise GeminiUnavailableError("No Gemini API key is configured on the server.")

    try:
        client = client_override or genai.Client(api_key=settings.gemini_api_key)
        prompt = _build_user_prompt(raw_request, context)

        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_INSTRUCTION,
                temperature=0.1,
                response_mime_type="application/json",
                response_schema=AIExtractionPayload,
            ),
        )
    except Exception as exc:
        raise GeminiUnavailableError(_classify_gemini_error(exc, settings.gemini_model)) from exc

    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, AIExtractionPayload):
        return parsed, settings.gemini_model

    raw_text = getattr(response, "text", None)
    if not raw_text or not isinstance(raw_text, str):
        raise GeminiUnavailableError("Gemini returned an empty response; falling back to offline analysis.")

    try:
        data = json.loads(raw_text)
        validated = AIExtractionPayload.model_validate(data)
        return validated, settings.gemini_model
    except (json.JSONDecodeError, ValidationError) as exc:
        raise GeminiUnavailableError(
            "Gemini returned a malformed structure; falling back to offline analysis."
        ) from exc
