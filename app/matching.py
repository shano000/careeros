"""Hybrid matching engine.

Layers, in order of confidence:
  1. exact term match          (confidence 1.0)
  2. phrase match              (1.0)
  3. synonym / acronym         (0.95)
  4. fuzzy match               (0.75-0.9, rapidfuzz token ratio >= 90)
A requirement is only 'matched' when evidence lines exist in the resume —
a related word nearby is not enough.
"""
from __future__ import annotations

import re

from rapidfuzz import fuzz

from . import taxonomy
from .models import (MatchEvidence, MatchMethod, ParsedJob, ParsedResume,
                     Requirement, RequirementMatch)
from .resume_parser import find_skill_evidence, _date_to_frac


def match_all(resume: ParsedResume, job: ParsedJob) -> list[RequirementMatch]:
    return [match_requirement(resume, r) for r in job.requirements]


def match_requirement(resume: ParsedResume, req: Requirement) -> RequirementMatch:
    from .models import KeywordCategory
    if req.category == KeywordCategory.EDUCATION and req.skill:
        m = _match_degree(resume, req)
    elif req.skill and taxonomy.canonicalize(req.skill):
        m = _match_taxonomy_skill(resume, req)
    elif req.skill:
        m = _match_literal(resume, req, req.skill)
    else:
        m = _match_years_only(resume, req)

    # years-of-experience validation for matched skills
    if m.matched and req.years_required:
        yrs = resume.total_experience_years
        if yrs is not None and yrs < req.years_required:
            m.explanation += (f" Note: requirement asks for "
                              f"{req.years_required:.0f}+ years; resume shows "
                              f"~{yrs:.1f} total years of dated experience.")
    return m


def _match_taxonomy_skill(resume: ParsedResume, req: Requirement) -> RequirementMatch:
    canon = taxonomy.canonicalize(req.skill)
    evidence_raw = find_skill_evidence(resume, canon)
    if evidence_raw:
        methods = set()
        for ev in evidence_raw:
            methods.add(MatchMethod.EXACT if ev["term"] == canon
                        else (MatchMethod.ACRONYM
                              if len(ev["term"]) <= 5 or len(canon) <= 5
                              else MatchMethod.SYNONYM))
        method = (MatchMethod.EXACT if MatchMethod.EXACT in methods
                  else next(iter(methods)))
        conf = 1.0 if method == MatchMethod.EXACT else 0.95
        in_experience = any(e["section"] == "experience" for e in evidence_raw)
        expl = (f"'{canon}' found in {len(evidence_raw)} place(s)"
                + (", including within work experience"
                   if in_experience else ", but only outside work experience"
                   " (e.g. skills list) — consider adding a supporting bullet")
                + f". Match method: {method.value}.")
        return RequirementMatch(
            requirement=req, matched=True, method=method, matched_term=canon,
            confidence=conf if in_experience else conf * 0.9,
            evidence=[MatchEvidence(text=e["text"], section=e["section"],
                                    line=e["line"]) for e in evidence_raw[:5]],
            explanation=expl)
    # fuzzy fallback against listed skills only (not free text — avoids
    # marking a skill present because a related word appears)
    return _fuzzy_against_skills(resume, req, canon)


def _match_literal(resume: ParsedResume, req: Requirement,
                   term: str) -> RequirementMatch:
    low = resume.raw_text.lower()
    if re.search(rf"(?<!\w){re.escape(term.lower())}(?!\w)", low):
        lines = [MatchEvidence(text=l.strip(), section="body", line=i)
                 for i, l in enumerate(resume.raw_text.splitlines())
                 if term.lower() in l.lower()][:5]
        return RequirementMatch(
            requirement=req, matched=True, method=MatchMethod.EXACT,
            matched_term=term, confidence=1.0, evidence=lines,
            explanation=f"'{term}' found verbatim in resume.")
    return _fuzzy_against_skills(resume, req, term)


def _fuzzy_against_skills(resume: ParsedResume, req: Requirement,
                          term: str) -> RequirementMatch:
    best_score, best_skill = 0.0, None
    for s in resume.skills:
        score = fuzz.token_sort_ratio(term.lower(), s.lower())
        if score > best_score:
            best_score, best_skill = score, s
    if best_score >= 90:
        return RequirementMatch(
            requirement=req, matched=True, method=MatchMethod.FUZZY,
            matched_term=best_skill, confidence=round(best_score / 100 * 0.9, 2),
            evidence=[MatchEvidence(text=best_skill, section="skills", line=0)],
            explanation=(f"'{term}' fuzzy-matched to listed skill "
                         f"'{best_skill}' ({best_score:.0f}% similarity). "
                         "Consider using the job posting's exact term."))
    return RequirementMatch(
        requirement=req, matched=False, method=MatchMethod.NONE,
        confidence=0.0,
        explanation=f"No evidence of '{term}' found in the resume.")


# degree level -> patterns that satisfy it (higher levels satisfy lower)
_DEGREE_LEVELS: list[tuple[str, re.Pattern]] = [
    ("doctorate", re.compile(r"\b(ph\.?d|doctorate|doctoral)\b", re.I)),
    ("master", re.compile(r"\b(m\.?b\.?a|m\.?s\.?c?|m\.?a\.?|master(?:'s)?)\b",
                          re.I)),
    ("bachelor", re.compile(r"\b(b\.?s\.?c?|b\.?a\.?|b\.?e\.?|"
                            r"bachelor(?:'s)?)\b", re.I)),
    ("associate", re.compile(r"\bassociate(?:'s)?\b", re.I)),
]
_LEVEL_RANK = {name: i for i, (name, _) in enumerate(_DEGREE_LEVELS)}


def _required_degree_level(term: str) -> str | None:
    for name, pat in _DEGREE_LEVELS:
        if pat.search(term):
            return name
    return None


def _match_degree(resume: ParsedResume, req: Requirement) -> RequirementMatch:
    need = _required_degree_level(req.skill or "")
    if need is None:
        return _match_literal(resume, req, req.skill or "")
    best: tuple[int, str] | None = None   # (rank, raw)
    for ed in resume.education:
        for name, pat in _DEGREE_LEVELS:
            if pat.search(ed.raw):
                if best is None or _LEVEL_RANK[name] < best[0]:
                    best = (_LEVEL_RANK[name], ed.raw)
                break
    if best is not None and best[0] <= _LEVEL_RANK[need]:
        held = _DEGREE_LEVELS[best[0]][0]
        return RequirementMatch(
            requirement=req, matched=True, method=MatchMethod.SYNONYM,
            matched_term=held, confidence=0.95,
            evidence=[MatchEvidence(text=best[1], section="education", line=0)],
            explanation=(f"Requirement asks for a {need}-level degree; resume "
                         f"education shows a {held}-level degree "
                         f"('{best[1][:60]}')."))
    return RequirementMatch(
        requirement=req, matched=False, method=MatchMethod.NONE,
        explanation=(f"No {need}-level (or higher) degree found in the "
                     "education section."))


def _match_years_only(resume: ParsedResume, req: Requirement) -> RequirementMatch:
    yrs = resume.total_experience_years
    if yrs is None:
        return RequirementMatch(
            requirement=req, matched=False, method=MatchMethod.NONE,
            explanation="Could not compute total experience (missing dates).")
    ok = req.years_required is None or yrs >= req.years_required
    ev = [MatchEvidence(text=e.raw[:100], section="experience",
                        line=e.source_lines[0])
          for e in resume.experience if e.start][:5]
    return RequirementMatch(
        requirement=req, matched=ok,
        method=MatchMethod.EXACT if ok else MatchMethod.NONE,
        confidence=0.9 if ok else 0.0, evidence=ev if ok else [],
        explanation=(f"Resume shows ~{yrs:.1f} years of dated experience vs "
                     f"{req.years_required:.0f}+ required."
                     if req.years_required else
                     f"Resume shows ~{yrs:.1f} years of dated experience."))


# ---------------------------------------------------------------- extras

def transferable_candidates(resume: ParsedResume, req: Requirement) -> list[dict]:
    """Adjacent skills the candidate does have, for transferable-gap analysis."""
    canon = taxonomy.canonicalize(req.skill or "")
    if not canon:
        return []
    out = []
    for adj in taxonomy.adjacent_skills(canon):
        ev = find_skill_evidence(resume, adj)
        if ev:
            out.append({"skill": adj, "evidence": ev[:3]})
    return out


def recency_weight(resume: ParsedResume, canon_skill: str) -> float:
    """1.0 if the skill appears in the most recent role, decaying with age."""
    ev = find_skill_evidence(resume, canon_skill)
    if not ev or not resume.experience:
        return 0.5
    dated = [e for e in resume.experience if e.start]
    if not dated:
        return 0.5
    latest = max(dated, key=lambda e: _date_to_frac(e.end))
    for item in ev:
        s, e = latest.source_lines
        if item["section"] == "experience":
            lo = min(x.source_lines[0] for x in dated)
            if item["line"] >= latest.source_lines[0]:
                return 1.0
    return 0.6
