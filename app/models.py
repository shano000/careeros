"""Core data models for the resume optimization platform.

Every generated claim carries provenance: it must trace back to source text
supplied by the user. Nothing is invented.
"""
from __future__ import annotations

from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


# ---------------------------------------------------------------- enums

class VerificationStatus(str, Enum):
    VERIFIED = "verified"                # present verbatim in a source document
    USER_CONFIRMED = "user_confirmed"    # user explicitly confirmed
    REWORDED = "reworded"                # wording improved, facts unchanged
    NEEDS_CONFIRMATION = "needs_confirmation"  # suggested metric / claim awaiting user
    UNSUPPORTED = "unsupported"          # cannot be used in output


class RequirementLevel(str, Enum):
    MANDATORY = "mandatory"
    PREFERRED = "preferred"


class KeywordCategory(str, Enum):
    JOB_TITLE = "job_title"
    HARD_SKILL = "hard_skill"
    TOOL = "tool"
    METHODOLOGY = "methodology"
    INDUSTRY_TERM = "industry_term"
    CERTIFICATION = "certification"
    EDUCATION = "education"
    LEADERSHIP = "leadership"
    BUSINESS_OUTCOME = "business_outcome"
    SOFT_SKILL = "soft_skill"
    ACTION_VERB = "action_verb"
    REGULATORY = "regulatory"


class GapType(str, Enum):
    DISQUALIFYING = "disqualifying"      # mandatory qualification genuinely absent
    ADDRESSABLE = "addressable"          # candidate has it; resume presents it poorly
    TRANSFERABLE = "transferable"        # adjacent, defensible experience exists
    GENUINE = "genuine"                  # non-mandatory qualification absent


class MatchMethod(str, Enum):
    EXACT = "exact"
    PHRASE = "phrase"
    SYNONYM = "synonym"
    ACRONYM = "acronym"
    FUZZY = "fuzzy"
    NONE = "none"


class SuggestionPriority(str, Enum):
    ESSENTIAL = "essential"
    PREFERRED = "preferred"
    OPTIONAL = "optional"


# ---------------------------------------------------------------- resume side

class ContactInfo(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    location: Optional[str] = None
    linkedin: Optional[str] = None
    urls: list[str] = Field(default_factory=list)


class ExperienceEntry(BaseModel):
    company: Optional[str] = None
    title: Optional[str] = None
    start: Optional[str] = None          # normalized YYYY-MM where possible
    end: Optional[str] = None            # None => present
    bullets: list[str] = Field(default_factory=list)
    raw: str = ""
    source_lines: tuple[int, int] = (0, 0)


class EducationEntry(BaseModel):
    institution: Optional[str] = None
    degree: Optional[str] = None
    field: Optional[str] = None
    year: Optional[str] = None
    raw: str = ""


class ResumeSection(BaseModel):
    name: str                            # canonical: summary, experience, education...
    heading_text: str                    # heading as written in document
    start_line: int
    end_line: int
    confidence: float = 1.0              # parsing confidence 0..1


class FormatFlag(BaseModel):
    code: str
    severity: str                        # info | warning | error
    message: str
    evidence: Optional[str] = None


class ParsedResume(BaseModel):
    raw_text: str
    ats_preview: str                     # plain-text reading-order preview
    contact: ContactInfo = Field(default_factory=ContactInfo)
    sections: list[ResumeSection] = Field(default_factory=list)
    experience: list[ExperienceEntry] = Field(default_factory=list)
    education: list[EducationEntry] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    format_flags: list[FormatFlag] = Field(default_factory=list)
    parsing_confidence: float = 1.0
    total_experience_years: Optional[float] = None
    integrity_flags: list[FormatFlag] = Field(default_factory=list)
    # projects / awards / volunteer / publications / languages bodies,
    # preserved so no detail is lost in the rebuilt resume
    extra_sections: dict[str, list[str]] = Field(default_factory=dict)


# ---------------------------------------------------------------- job side

class Requirement(BaseModel):
    text: str                            # requirement as extracted
    skill: Optional[str] = None          # canonical skill name if identified
    category: KeywordCategory
    level: RequirementLevel
    importance: float                    # 0..1
    years_required: Optional[float] = None
    evidence: str = ""                   # JD line the requirement came from


class ParsedJob(BaseModel):
    raw_text: str
    title: Optional[str] = None
    seniority: Optional[str] = None
    location: Optional[str] = None
    remote: Optional[str] = None         # remote | hybrid | onsite
    requirements: list[Requirement] = Field(default_factory=list)
    responsibilities: list[str] = Field(default_factory=list)
    keywords: dict[str, list[str]] = Field(default_factory=dict)  # category -> terms


# ---------------------------------------------------------------- matching

class MatchEvidence(BaseModel):
    """Where in the resume a requirement was demonstrated."""
    text: str
    section: str
    line: int


class RequirementMatch(BaseModel):
    requirement: Requirement
    matched: bool
    method: MatchMethod = MatchMethod.NONE
    matched_term: Optional[str] = None
    confidence: float = 0.0
    evidence: list[MatchEvidence] = Field(default_factory=list)
    explanation: str = ""


class Gap(BaseModel):
    requirement: Requirement
    gap_type: GapType
    explanation: str
    recommended_action: str
    adjacent_evidence: list[MatchEvidence] = Field(default_factory=list)


# ---------------------------------------------------------------- scoring

class SubScore(BaseModel):
    name: str
    points: float
    max_points: float
    explanation: str
    details: list[str] = Field(default_factory=list)


class ScoreReport(BaseModel):
    total: float
    max_total: float = 100.0
    subscores: list[SubScore]
    mandatory_pass: bool
    mandatory_missing: list[str] = Field(default_factory=list)
    preferred_coverage: float = 0.0      # 0..1
    keyword_stuffing_risk: str = "low"   # low | medium | high
    risks: list[str] = Field(default_factory=list)
    disclaimer: str = (
        "This score estimates alignment and parseability. It is not a guarantee "
        "of selection, and no ATS vendor's proprietary ranking is reproduced."
    )


# ---------------------------------------------------------------- optimization

class Suggestion(BaseModel):
    original: Optional[str] = None
    proposed: str
    reason: str
    requirement_addressed: Optional[str] = None
    source_evidence: Optional[str] = None
    priority: SuggestionPriority
    verification: VerificationStatus
    metric_opportunity: bool = False
    metric_question: Optional[str] = None
    estimated_score_effect: str = ""
    example: Optional[str] = None        # illustrative rewrite; [brackets]
                                         # mark placeholders the user must
                                         # fill with real facts
    role_criteria: Optional[str] = None  # the JD criteria this relates to
    add_skill: Optional[str] = None      # if set, approving adds this skill
                                         # to the Skills section (must be
                                         # evidenced in the user's own resume)


class AnalysisResult(BaseModel):
    resume: ParsedResume
    job: ParsedJob
    matches: list[RequirementMatch]
    gaps: list[Gap]
    score: ScoreReport
    suggestions: list[Suggestion]
    ats_reports: list[dict] = Field(default_factory=list)
    recruiter_view: dict = Field(default_factory=dict)
