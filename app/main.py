"""Starlette ASGI application and API routes for BriefReady 2.0."""

from __future__ import annotations

from pathlib import Path
import re

from pydantic import ValidationError
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from app import __version__
from app.analyzer import analyze_request
from app.clarifier import apply_clarifications
from app.config import get_settings
from app.exporter import format_markdown_brief, generate_pdf_brief
from app.models import (
    AnalyzeRequestInput,
    BriefUpdateInput,
    ClarificationSubmitInput,
    ExportRequestInput,
)

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


def _validation_error_response(exc: ValidationError) -> JSONResponse:
    errors = exc.errors(include_context=False)
    first_msg = errors[0].get("msg", "Invalid input.") if errors else "Invalid input."
    # Strip Pydantic's "Value error, " prefix for clean UX
    clean_msg = re.sub(r"^Value error,\s*", "", str(first_msg))
    return JSONResponse({"error": clean_msg, "details": errors}, status_code=422)


async def index(request: Request) -> Response:
    return FileResponse(STATIC_DIR / "index.html")


async def api_health(request: Request) -> JSONResponse:
    settings = get_settings()
    return JSONResponse(
        {
            "status": "ok",
            "version": __version__,
            "gemini_configured": settings.has_gemini_key,
            "gemini_model": settings.gemini_model if settings.has_gemini_key else None,
            "offline_available": True,
        }
    )


async def api_analyze(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)

    try:
        payload = AnalyzeRequestInput.model_validate(body)
    except ValidationError as exc:
        return _validation_error_response(exc)

    try:
        result = analyze_request(payload, settings=get_settings())
        return JSONResponse(result.model_dump())
    except Exception:
        return JSONResponse(
            {"error": "Unable to complete analysis due to an unexpected internal error."},
            status_code=500,
        )


async def api_clarify(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)

    try:
        payload = ClarificationSubmitInput.model_validate(body)
    except ValidationError as exc:
        return _validation_error_response(exc)

    try:
        updated = apply_clarifications(payload.analysis, payload.answers)
        return JSONResponse(updated.model_dump())
    except Exception:
        return JSONResponse(
            {"error": "Failed to process clarification answers."},
            status_code=500,
        )


async def api_update_brief(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)

    try:
        payload = BriefUpdateInput.model_validate(body)
    except ValidationError as exc:
        return _validation_error_response(exc)

    updated = payload.analysis.model_copy(deep=True)
    if payload.brief_sections is not None:
        updated.brief_sections = payload.brief_sections
    if payload.checklist is not None:
        updated.checklist = payload.checklist
    return JSONResponse(updated.model_dump())


async def api_export(request: Request) -> Response:
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "Invalid JSON request body."}, status_code=400)

    try:
        payload = ExportRequestInput.model_validate(body)
    except ValidationError as exc:
        return _validation_error_response(exc)

    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", payload.analysis.summary.project_name.lower()).strip("-") or "project-brief"

    if payload.format == "markdown":
        md = format_markdown_brief(
            payload.analysis,
            include_questions=payload.include_questions,
            include_checklist=payload.include_checklist,
        )
        return Response(
            content=md,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-brief.md"'},
        )

    if payload.format == "json":
        return Response(
            content=payload.analysis.model_dump_json(indent=2),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{slug}-brief.json"'},
        )

    try:
        pdf_bytes = generate_pdf_brief(
            payload.analysis,
            include_questions=payload.include_questions,
            include_checklist=payload.include_checklist,
        )
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{slug}-brief.pdf"'},
        )
    except Exception:
        return JSONResponse(
            {"error": "Failed to generate PDF export. You can still copy or download Markdown."},
            status_code=500,
        )


def create_app() -> Starlette:
    routes = [
        Route("/", index, methods=["GET"]),
        Route("/api/health", api_health, methods=["GET"]),
        Route("/api/analyze", api_analyze, methods=["POST"]),
        Route("/api/clarify", api_clarify, methods=["POST"]),
        Route("/api/brief/update", api_update_brief, methods=["POST"]),
        Route("/api/export", api_export, methods=["POST"]),
        Mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static"),
    ]
    return Starlette(debug=False, routes=routes)


app = create_app()
