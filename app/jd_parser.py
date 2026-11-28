"""Job-description intelligence: requirements, mandatory vs preferred,
keyword classification, importance scoring.
"""
from __future__ import annotations

import re

from . import taxonomy
from .models import (KeywordCategory, ParsedJob, Requirement, RequirementLevel)

MANDATORY_HEAD_RE = re.compile(
    r"^(requirements?|required qualifications?|minimum qualifications?|"
    r"basic qualifications?|what you(?:'ll)? need|must[- ]haves?|"
    r"qualifications?)\s*:?\s*$", re.I)
PREFERRED_HEAD_RE = re.compile(
    r"^(preferred qualifications?|nice[- ]to[- ]haves?|bonus(?: points)?|"
    r"preferred|desired qualifications?|plus(?:es)?)\s*:?\s*$", re.I)
RESP_HEAD_RE = re.compile(
    r"^(responsibilities|what you(?:'ll)? do|the role|your role|duties|"
    r"day[- ]to[- ]day|in this role)\s*:?\s*$", re.I)

PREFERRED_INLINE_RE = re.compile(
    r"\b(preferred|a plus|nice to have|bonus|is desirable|desired|ideally)\b",
    re.I)
MANDATORY_INLINE_RE = re.compile(
    r"\b(required|must have|must be|minimum of|at least)\b", re.I)

YEARS_RE = re.compile(r"(\d+)\s*\+?\s*(?:-\s*\d+\s*)?years?", re.I)
DEGREE_RE = re.compile(
    r"\b(ph\.?d|doctorate|m\.?b\.?a|master(?:'s)?(?:\s+degree)?|"
    r"bachelor(?:'s)?(?:\s+degree)?|b\.?s\.?|m\.?s\.?|associate(?:'s)?)\b",
    re.I)
CLEARANCE_RE = re.compile(r"\b(security clearance|ts/sci|top secret|secret "
                          r"clearance)\b", re.I)
AUTH_RE = re.compile(r"\b(work authorization|authorized to work|visa "
                     r"sponsorship|us citizen(?:ship)?)\b", re.I)

TITLE_SENIORITY = [
    ("principal", "principal"), ("staff", "staff"), ("senior", "senior"),
    ("sr.", "senior"), ("sr ", "senior"), ("lead", "lead"),
    ("director", "director"), ("vp", "executive"),
    ("vice president", "executive"), ("chief", "executive"),
    ("head of", "director"), ("junior", "junior"), ("jr", "junior"),
    ("intern", "intern"), ("entry", "entry"),
]

BULLET_RE = re.compile(r"^\s*[-•*▪◦‣·]\s*")


def parse_job(text: str, title_hint: str | None = None) -> ParsedJob:
    lines = [ln.strip() for ln in text.splitlines()]
    title = title_hint or _guess_title(lines)
    seniority = _guess_seniority(title or "", text)
    remote = _guess_remote(text)

    zones = _split_zones(lines)
    requirements: list[Requirement] = []
    seen: set[tuple[str, str]] = set()

    for zone, zlines in zones.items():
        if zone == "responsibilities":
            continue
        default_level = (RequirementLevel.PREFERRED if zone == "preferred"
                         else RequirementLevel.MANDATORY)
        for ln in zlines:
            t = BULLET_RE.sub("", ln).strip()
            if not t or MANDATORY_HEAD_RE.match(t) or PREFERRED_HEAD_RE.match(t):
                continue
            level = default_level
            if zone == "other":
                # only pull requirement-looking lines from untagged zones
                if not (MANDATORY_INLINE_RE.search(t) or YEARS_RE.search(t)
                        or DEGREE_RE.search(t) or CLEARANCE_RE.search(t)):
                    continue
            if PREFERRED_INLINE_RE.search(t):
                level = RequirementLevel.PREFERRED
            for req in _requirements_from_line(t, level):
                key = (req.skill or req.text.lower(), req.level.value)
                if key not in seen:
                    seen.add(key)
                    requirements.append(req)

    responsibilities = [BULLET_RE.sub("", l).strip()
                        for l in zones.get("responsibilities", [])
                        if BULLET_RE.sub("", l).strip()
                        and not RESP_HEAD_RE.match(l)]

    _score_importance(requirements, text, responsibilities)
    keywords = _classify_keywords(requirements)

    return ParsedJob(raw_text=text, title=title, seniority=seniority,
                     remote=remote, requirements=requirements,
                     responsibilities=responsibilities, keywords=keywords)


# ---------------------------------------------------------------- zones

def _split_zones(lines: list[str]) -> dict[str, list[str]]:
    zones: dict[str, list[str]] = {"mandatory": [], "preferred": [],
                                   "responsibilities": [], "other": []}
    current = "other"
    for ln in lines:
        if MANDATORY_HEAD_RE.match(ln):
            current = "mandatory"
            continue
        if PREFERRED_HEAD_RE.match(ln):
            current = "preferred"
            continue
        if RESP_HEAD_RE.match(ln):
            current = "responsibilities"
            continue
        # a fresh unrelated heading resets zone
        if ln and len(ln) < 40 and ln.endswith(":") and current != "other":
            current = "other"
        zones[current].append(ln)
    return zones


# ---------------------------------------------------------------- requirements

def _requirements_from_line(text: str, level: RequirementLevel) -> list[Requirement]:
    reqs: list[Requirement] = []
    low = text.lower()
    years = None
    ym = YEARS_RE.search(text)
    if ym:
        years = float(ym.group(1))

    # skills via taxonomy (longest-first prevents substring shadowing)
    matched_spans: list[tuple[int, int]] = []
    for term in taxonomy.ALL_TERMS:
        for m in re.finditer(rf"(?<![\w+#]){re.escape(term)}(?![\w+])", low):
            span = m.span()
            if any(s <= span[0] and span[1] <= e for s, e in matched_spans):
                continue
            matched_spans.append(span)
            canon = taxonomy.canonicalize(term)
            if canon is None:
                continue
            if canon in taxonomy.SOFT_SKILLS:
                cat = KeywordCategory.SOFT_SKILL
            elif canon in taxonomy.CERT_TERMS:
                cat = KeywordCategory.CERTIFICATION
            else:
                cat = KeywordCategory.HARD_SKILL
            reqs.append(Requirement(text=text, skill=canon, category=cat,
                                    level=level, importance=0.5,
                                    years_required=years, evidence=text))

    # degree
    dm = DEGREE_RE.search(text)
    if dm:
        reqs.append(Requirement(text=text, skill=dm.group(0).lower(),
                                category=KeywordCategory.EDUCATION, level=level,
                                importance=0.5, evidence=text))
    # clearance / work auth are always treated mandatory when stated
    for rx, cat in ((CLEARANCE_RE, KeywordCategory.REGULATORY),
                    (AUTH_RE, KeywordCategory.REGULATORY)):
        m = rx.search(text)
        if m:
            reqs.append(Requirement(text=text, skill=m.group(0).lower(),
                                    category=cat,
                                    level=RequirementLevel.MANDATORY,
                                    importance=0.9, evidence=text))
    # bare years-of-experience requirement with no recognized skill
    if years and not reqs:
        reqs.append(Requirement(text=text, skill=None,
                                category=KeywordCategory.INDUSTRY_TERM,
                                level=level, importance=0.5,
                                years_required=years, evidence=text))
    return reqs


# ---------------------------------------------------------------- importance

def _score_importance(reqs: list[Requirement], full_text: str,
                      responsibilities: list[str]) -> None:
    low_full = full_text.lower()
    resp_text = " ".join(responsibilities).lower()
    n_lines = max(len(full_text.splitlines()), 1)
    for r in reqs:
        score = 0.45 if r.level == RequirementLevel.MANDATORY else 0.25
        term = (r.skill or r.text).lower()
        # repetition — capped so repetition alone can't dominate
        occurrences = low_full.count(term)
        score += min(occurrences, 3) * 0.05
        # appears within core responsibilities
        if r.skill and r.skill in resp_text:
            score += 0.15
        # early placement
        pos = low_full.find(term)
        if pos != -1 and pos < len(low_full) * 0.3:
            score += 0.05
        # specificity: multiword/certification/regulatory terms are searchier
        if r.category in (KeywordCategory.CERTIFICATION,
                          KeywordCategory.REGULATORY):
            score += 0.15
        elif r.skill and (" " in r.skill or "/" in r.skill):
            score += 0.05
        if r.category == KeywordCategory.SOFT_SKILL:
            score -= 0.1
        r.importance = round(max(0.05, min(score, 1.0)), 2)


def _classify_keywords(reqs: list[Requirement]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for r in reqs:
        if r.skill:
            out.setdefault(r.category.value, [])
            if r.skill not in out[r.category.value]:
                out[r.category.value].append(r.skill)
    return out


# ---------------------------------------------------------------- role info

def _guess_title(lines: list[str]) -> str | None:
    for ln in lines[:6]:
        t = ln.strip()
        if t and len(t) < 80 and not t.endswith(".") and len(t.split()) <= 8:
            return t
    return None


def _guess_seniority(title: str, text: str) -> str | None:
    low = (title + " " + text[:400]).lower()
    for token, level in TITLE_SENIORITY:
        if token in low:
            return level
    return "mid"


def _guess_remote(text: str) -> str | None:
    low = text.lower()
    if "hybrid" in low:
        return "hybrid"
    if re.search(r"\bfully remote\b|\bremote[- ]first\b|\b100% remote\b|\bremote\b",
                 low):
        return "remote"
    if re.search(r"\bon[- ]?site\b|\bin[- ]office\b", low):
        return "onsite"
    return None
