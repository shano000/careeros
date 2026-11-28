"""End-to-end analysis pipeline (also used by tests and CLI)."""
from __future__ import annotations

from . import ats, extraction, gaps, integrity, jd_parser, matching, optimizer, \
    resume_parser, scoring
from .models import AnalysisResult


def analyze_bytes(resume_bytes: bytes, resume_filename: str,
                  jd_text: str, job_title: str | None = None) -> AnalysisResult:
    ext = extraction.extract(resume_bytes, resume_filename)
    return analyze_text(ext.text, jd_text, job_title,
                        format_flags=ext.flags)


def analyze_text(resume_text: str, jd_text: str,
                 job_title: str | None = None,
                 format_flags=None) -> AnalysisResult:
    resume = resume_parser.parse_resume(resume_text, format_flags or [])
    resume.integrity_flags = integrity.check_integrity(resume, jd_text)
    job = jd_parser.parse_job(jd_text, title_hint=job_title)
    matches = matching.match_all(resume, job)
    gap_list = gaps.analyze_gaps(resume, matches)
    report = scoring.score(resume, job, matches)
    suggestions = optimizer.suggest(resume, job, matches, gap_list)
    ats_reports = ats.simulate(resume)
    recruiter = optimizer.recruiter_view(resume, job, matches)
    return AnalysisResult(resume=resume, job=job, matches=matches,
                          gaps=gap_list, score=report,
                          suggestions=suggestions, ats_reports=ats_reports,
                          recruiter_view=recruiter)
