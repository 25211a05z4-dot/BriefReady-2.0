"""Pydantic data models and validation schemas for BriefReady 2.0."""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator

Classification = Literal["Confirmed", "Unclear", "Missing"]
PriorityLevel = Literal["High", "Medium", "Low"]
DecisionStatus = Literal["Selected", "Suggested", "Unresolved"]
AnalysisMode = Literal["gemini", "offline"]
BriefSectionStatus = Literal["Confirmed", "Partially Confirmed", "Clarified", "To be confirmed"]
ChecklistStatus = Literal["Confirmed", "Clarified", "Pending Confirmation"]
AnswerStatus = Literal["unanswered", "answered_sufficient", "answered_insufficient"]


class ProjectContextInput(BaseModel):
    """Optional user-provided project metadata (never mandatory)."""

    project_title: str = Field(default="", max_length=120)
    client_name: str = Field(default="", max_length=120)
    project_type: str = Field(default="", max_length=120)
    notes: str = Field(default="", max_length=1000)

    @field_validator("project_title", "client_name", "project_type", "notes", mode="before")
    @classmethod
    def clean_optional(cls, v: object) -> str:
        return str(v or "").strip()


class AnalyzeRequestInput(BaseModel):
    """Validated incoming request payload for project analysis."""

    raw_request: str = Field(..., description="Informal client project request text.")
    context: ProjectContextInput = Field(default_factory=ProjectContextInput)
    prefer_offline: bool = Field(default=False)

    @field_validator("raw_request", mode="before")
    @classmethod
    def validate_raw_request(cls, v: object) -> str:
        text = str(v or "").strip()
        if not text:
            raise ValueError("Please paste or enter a client project request before analyzing.")
        if len(text) < 15:
            raise ValueError(
                "The project request is too short (minimum 15 characters). "
                "Please include a few details about what needs to be built."
            )
        if len(text) > 25000:
            raise ValueError("The project request exceeds the 25,000 character limit.")
        return text


class RequirementItem(BaseModel):
    """A single extracted requirement classified as Confirmed, Unclear, or Missing."""

    id: str
    name: str
    category: str
    description: str
    classification: Classification
    evidence: Optional[str] = None
    explanation: str = ""
    clarified_by_user: bool = False
    clarification_answer: Optional[str] = None
    original_classification: Optional[Classification] = None
    related_question_id: Optional[str] = None


class VaguePhraseItem(BaseModel):
    """A vague or subjective phrase detected in the original request."""

    id: str
    phrase: str
    why_unclear: str
    needs_clarification: str
    suggested_question: str
    resolved: bool = False


class DecisionItem(BaseModel):
    """A technical or project decision (Selected, Suggested, or Unresolved)."""

    id: str
    topic: str
    status: DecisionStatus
    selected_option: Optional[str] = None
    mentioned_options: list[str] = Field(default_factory=list)
    evidence: Optional[str] = None
    explanation: str = ""
    clarified_by_user: bool = False


class ClarificationQuestion(BaseModel):
    """A prioritised clarification question linked to unclear/missing items."""

    id: str
    question: str
    priority: PriorityLevel
    why_it_matters: str
    target_requirement_ids: list[str] = Field(default_factory=list)
    target_decision_ids: list[str] = Field(default_factory=list)
    answer: Optional[str] = None
    answered_at: Optional[str] = None
    answer_status: AnswerStatus = "unanswered"
    resolution_note: Optional[str] = None


class BriefSection(BaseModel):
    """A structured section in the generated editable project brief."""

    id: str
    title: str
    content: str
    status: BriefSectionStatus
    source_tags: list[str] = Field(default_factory=list)
    is_edited: bool = False


class ChecklistItem(BaseModel):
    """An interactive deliverable or pending verification task."""

    id: str
    title: str
    status: ChecklistStatus
    completed: bool = False
    related_requirement: Optional[str] = None
    notes: str = ""
    is_custom: bool = False


class AnalysisSummary(BaseModel):
    """High-level summary metrics for the analyzed request."""

    project_name: str
    project_purpose: str
    confirmed_count: int
    unclear_count: int
    missing_count: int
    vague_count: int
    unresolved_decisions_count: int
    clarity_score: int = Field(ge=0, le=100)


class AnalysisResult(BaseModel):
    """Complete state of an analyzed BriefReady 2.0 session."""

    session_id: str
    original_request: str
    optional_context: ProjectContextInput = Field(default_factory=ProjectContextInput)
    mode: AnalysisMode
    model_name: Optional[str] = None
    mode_reason: str
    summary: AnalysisSummary
    requirements: list[RequirementItem]
    vague_phrases: list[VaguePhraseItem]
    decisions: list[DecisionItem]
    questions: list[ClarificationQuestion]
    brief_sections: list[BriefSection]
    checklist: list[ChecklistItem]
    warnings: list[str] = Field(default_factory=list)


class ClarificationAnswerItem(BaseModel):
    """A single question answer submitted by the user."""

    question_id: str
    answer: str = Field(default="", max_length=4000)

    @field_validator("answer", mode="before")
    @classmethod
    def strip_answer(cls, v: object) -> str:
        return str(v or "").strip()


class ClarificationSubmitInput(BaseModel):
    """Payload to apply one or more clarification answers and regenerate brief/checklist."""

    analysis: AnalysisResult
    answers: list[ClarificationAnswerItem]


class BriefUpdateInput(BaseModel):
    """Payload to save user edits to brief sections or checklist items."""

    analysis: AnalysisResult
    brief_sections: Optional[list[BriefSection]] = None
    checklist: Optional[list[ChecklistItem]] = None


class ExportRequestInput(BaseModel):
    """Payload for exporting the latest edited brief/questions/checklist."""

    analysis: AnalysisResult
    format: Literal["pdf", "markdown", "json"] = "pdf"
    include_questions: bool = True
    include_checklist: bool = True


# ---- Structured schema specifically for Gemini AI extraction output ----

class AIExtractedRequirement(BaseModel):
    name: str
    category: str
    description: str
    classification: Classification
    evidence: Optional[str] = None
    explanation: str = ""


class AIExtractedVaguePhrase(BaseModel):
    phrase: str
    why_unclear: str
    needs_clarification: str
    suggested_question: str


class AIExtractedDecision(BaseModel):
    topic: str
    status: DecisionStatus
    selected_option: Optional[str] = None
    mentioned_options: list[str] = Field(default_factory=list)
    evidence: Optional[str] = None
    explanation: str = ""


class AIExtractedQuestion(BaseModel):
    question: str
    priority: PriorityLevel
    why_it_matters: str
    related_topics: list[str] = Field(default_factory=list)


class AIExtractionPayload(BaseModel):
    """Strict structured JSON schema expected from Gemini API."""

    project_name: str = "To be confirmed"
    project_purpose: str = "To be confirmed"
    target_audience: str = "To be confirmed"
    requirements: list[AIExtractedRequirement] = Field(default_factory=list)
    vague_phrases: list[AIExtractedVaguePhrase] = Field(default_factory=list)
    decisions: list[AIExtractedDecision] = Field(default_factory=list)
    questions: list[AIExtractedQuestion] = Field(default_factory=list)
