"""Tests for input validation and edge-case rejection."""

import pytest
from pydantic import ValidationError

from app.models import AnalyzeRequestInput


def test_empty_request_rejected():
    with pytest.raises(ValidationError) as exc:
        AnalyzeRequestInput(raw_request="   ")
    assert "paste or enter" in str(exc.value).lower()


def test_short_request_rejected():
    with pytest.raises(ValidationError) as exc:
        AnalyzeRequestInput(raw_request="Make a site")
    assert "too short" in str(exc.value).lower()


def test_oversized_request_rejected():
    with pytest.raises(ValidationError):
        AnalyzeRequestInput(raw_request="a" * 25001)


def test_optional_context_not_required():
    req = AnalyzeRequestInput(raw_request="Build a portfolio website with Home and Contact pages.")
    assert req.context.project_title == ""
    assert req.context.client_name == ""
