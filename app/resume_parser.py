"""Resume structure parser: sections, contact, experience, education, skills.

Deterministic, rule-based (auditable) parsing over extracted plain text.
Also produces the ATS reading-order preview and per-section confidence.
"""
from __future__ import annotations

import re
from datetime import date

from . import taxonomy
from .models import (ContactInfo, EducationEntry, ExperienceEntry, FormatFlag,
                     ParsedResume, ResumeSection)

# canonical section -> heading synonyms
SECTION_HEADINGS: dict[str, list[str]] = {
    "summary": ["summary", "professional summary", "profile", "objective",
                "about", "about me", "career summary", "executive summary"],
    "experience": ["experience", "work experience", "professional experience",
                   "employment", "employment history", "work history",
                   "career history", "relevant experience"],
    "education": ["education", "academic background", "academics",
                  "education and training"],
    "skills": ["skills", "technical skills", "core competencies", "competencies",
               "skills & tools", "technologies", "areas of expertise",
               "skills and abilities"],
    "certifications": ["certifications", "certificates", "licenses",
                       "licenses and certifications",
                       "certifications & licenses"],
    "projects": ["projects", "selected projects", "personal projects",
                 "key projects"],
    "awards": ["awards", "honors", "awards and honors", "achievements",
               "recognition"],
    "volunteer": ["volunteer", "volunteering", "volunteer experience",
                  "community involvement"],
    "publications": ["publications", "papers", "research"],
    "languages": ["languages"],
}

_HEADING_LOOKUP = {h: canon for canon, heads in SECTION_HEADINGS.items()
                   for h in heads}

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_RE = re.compile(r"(?:\+?\d{1,2}[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}")
LINKEDIN_RE = re.compile(r"linkedin\.com/in/[\w-]+", re.I)
URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.I)

MONTHS = {m.lower(): i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July", "August",
     "September", "October", "November", "December"], 1)}
for m, i in list(MONTHS.items()):
    MONTHS[m[:3]] = i

DATE_RANGE_RE = re.compile(
    r"(?P<s>(?:19|20)\d{2}-(?:0?[1-9]|1[0-2])(?!\d)|(?:[A-Za-z]{3,9}\.?\s+)?(?:19|20)\d{2}|\d{1,2}/(?:19|20)\d{2})"
    r"\s*(?:-|–|—|to|through)\s*"
    r"(?P<e>(?:19|20)\d{2}-(?:0?[1-9]|1[0-2])(?!\d)|(?:[A-Za-z]{3,9}\.?\s+)?(?:19|20)\d{2}|\d{1,2}/(?:19|20)\d{2}"
    r"|present|current|now|ongoing)",
    re.I)

BULLET_RE = re.compile(r"^\s*[-•*▪◦‣·]\s*")

DEGREE_RE = re.compile(
    r"\b(ph\.?d|doctorate|m\.?b\.?a|m\.?s\.?c?|m\.?a\.?|master(?:'s)?|"
    r"b\.?s\.?c?|b\.?a\.?|b\.?e\.?|bachelor(?:'s)?|associate(?:'s)?)\b", re.I)


def _norm_date(tok: str) -> str | None:
    tok = tok.strip().rstrip(".").lower()
    if tok in ("present", "current", "now", "ongoing"):
        return None
    m = re.match(r"([a-z]{3,9})\.?\s+((?:19|20)\d{2})", tok)
    if m and m.group(1)[:3] in MONTHS:
        return f"{m.group(2)}-{MONTHS[m.group(1)[:3]]:02d}"
    m = re.match(r"((?:19|20)\d{2})-(\d{1,2})$", tok)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}"
    m = re.match(r"(\d{1,2})/((?:19|20)\d{2})", tok)
    if m:
        return f"{m.group(2)}-{int(m.group(1)):02d}"
    m = re.match(r"((?:19|20)\d{2})", tok)
    if m:
        return f"{m.group(1)}-01"
    return None


def _date_to_frac(d: str | None) -> float:
    if d is None:
        today = date.today()
        return today.year + (today.month - 1) / 12
    y, mo = d.split("-")
    return int(y) + (int(mo) - 1) / 12


def parse_resume(text: str, format_flags: list[FormatFlag] | None = None) -> ParsedResume:
    lines = [ln.rstrip() for ln in text.splitlines()]
    sections = _detect_sections(lines)
    contact = _parse_contact(lines, sections)
    experience = _parse_experience(lines, sections)
    education = _parse_education(lines, sections)
    skills = _parse_skills(lines, sections, text)
    certs = _parse_certifications(lines, sections)

    total_years = _total_experience_years(experience)
    ats_preview = _build_ats_preview(lines, sections)
    extra = {}
    for name in ("projects", "awards", "volunteer", "publications",
                 "languages"):
        body, _ = _section_lines(lines, sections, name)
        cleaned = [BULLET_RE.sub("", l).strip() for l in body if l.strip()]
        if cleaned:
            extra[name] = cleaned

    flags = list(format_flags or [])
    if not any(s.name == "experience" for s in sections):
        flags.append(FormatFlag(
            code="no_experience_section", severity="error",
            message="No recognizable Experience section heading found; ATS may "
                    "classify employment history incorrectly."))
    if not contact.email:
        flags.append(FormatFlag(
            code="no_email", severity="error",
            message="No email address detected in the resume body."))
    if not contact.phone:
        flags.append(FormatFlag(
            code="no_phone", severity="warning",
            message="No phone number detected in the resume body."))

    confidence = _overall_confidence(sections, experience, contact)

    return ParsedResume(
        raw_text=text, ats_preview=ats_preview, contact=contact,
        sections=sections, experience=experience, education=education,
        skills=skills, certifications=certs, format_flags=flags,
        parsing_confidence=confidence, total_experience_years=total_years,
        extra_sections=extra)


# ---------------------------------------------------------------- sections

def _is_heading(line: str) -> str | None:
    stripped = line.strip().strip(":").strip()
    if not stripped or len(stripped) > 45:
        return None
    key = re.sub(r"\s+", " ", stripped.lower())
    canon = _HEADING_LOOKUP.get(key)
    if canon:
        return canon
    # ALL-CAPS heading variant
    if stripped.isupper():
        return _HEADING_LOOKUP.get(key)
    return None


def _detect_sections(lines: list[str]) -> list[ResumeSection]:
    marks: list[tuple[int, str, str]] = []
    for i, ln in enumerate(lines):
        canon = _is_heading(ln)
        if canon:
            marks.append((i, canon, ln.strip()))
    sections: list[ResumeSection] = []
    for j, (start, canon, head) in enumerate(marks):
        end = marks[j + 1][0] - 1 if j + 1 < len(marks) else len(lines) - 1
        body = [l for l in lines[start + 1:end + 1] if l.strip()]
        conf = 1.0 if body else 0.4
        sections.append(ResumeSection(
            name=canon, heading_text=head, start_line=start, end_line=end,
            confidence=conf))
    return sections


def _section_lines(lines: list[str], sections: list[ResumeSection],
                   name: str) -> tuple[list[str], int]:
    for s in sections:
        if s.name == name:
            return lines[s.start_line + 1:s.end_line + 1], s.start_line + 1
    return [], 0


# ---------------------------------------------------------------- contact

def _parse_contact(lines: list[str], sections: list[ResumeSection]) -> ContactInfo:
    head_end = sections[0].start_line if sections else min(8, len(lines))
    header = "\n".join(lines[:max(head_end, 5)])
    whole = "\n".join(lines)
    email = EMAIL_RE.search(whole)
    phone = PHONE_RE.search(whole)
    linkedin = LINKEDIN_RE.search(whole)
    urls = [u.rstrip(".,)") for u in URL_RE.findall(header)]
    name = None
    for ln in lines[:5]:
        t = ln.strip()
        if (t and not EMAIL_RE.search(t) and not PHONE_RE.search(t)
                and not URL_RE.search(t) and 1 < len(t.split()) <= 5
                and not _is_heading(t) and re.match(r"^[A-Za-z .,'’-]+$", t)):
            name = t
            break
    location = None
    loc_m = re.search(r"([A-Z][a-zA-Z .]+,\s*[A-Z]{2})(?!\w)", header)
    if loc_m:
        location = loc_m.group(1)
    return ContactInfo(
        name=name, email=email.group(0) if email else None,
        phone=phone.group(0) if phone else None, location=location,
        linkedin=linkedin.group(0) if linkedin else None, urls=urls)


# ---------------------------------------------------------------- experience

def _parse_experience(lines: list[str],
                      sections: list[ResumeSection]) -> list[ExperienceEntry]:
    body, offset = _section_lines(lines, sections, "experience")
    if not body:
        return []
    entries: list[ExperienceEntry] = []
    current: ExperienceEntry | None = None
    pending_header: list[str] = []

    def flush():
        nonlocal current, pending_header
        if current:
            entries.append(current)
        current = None
        pending_header = []

    for idx, ln in enumerate(body):
        t = ln.strip()
        if not t:
            continue
        dm = DATE_RANGE_RE.search(t)
        if dm and not BULLET_RE.match(ln):
            flush()
            header_text = (" ".join(pending_header + [t])).strip()
            company, title = _split_company_title(
                re.sub(r"\(\s*\)", "", DATE_RANGE_RE.sub("", header_text)).strip(" -–—|,()"))
            current = ExperienceEntry(
                company=company, title=title,
                start=_norm_date(dm.group("s")), end=_norm_date(dm.group("e")),
                raw=header_text, source_lines=(offset + idx, offset + idx))
            pending_header = []
        elif BULLET_RE.match(ln):
            if current is None:
                current = ExperienceEntry(raw=t, source_lines=(offset + idx,
                                                               offset + idx))
            current.bullets.append(BULLET_RE.sub("", t).strip())
        else:
            if current is not None and current.bullets:
                # continuation of previous bullet
                current.bullets[-1] += " " + t
            elif current is not None and not current.bullets:
                # secondary header line (title on separate line)
                if current.title is None:
                    c, ti = _split_company_title(t)
                    current.title = ti or c
                else:
                    current.bullets.append(t)
            else:
                pending_header.append(t)
                if len(pending_header) > 2:
                    pending_header.pop(0)
    flush()
    return entries


def _split_company_title(text: str) -> tuple[str | None, str | None]:
    text = text.strip(" -–—|,\t")
    if not text:
        return None, None
    for sep in ["|", " – ", " — ", " - ", ", ", "\t", " at "]:
        if sep in text:
            a, b = text.split(sep, 1)
            a, b = a.strip(), b.strip()
            # heuristic: title words appear in one of them
            if _looks_like_title(a) and not _looks_like_title(b):
                return b or None, a or None
            return a or None, b or None
    if _looks_like_title(text):
        return None, text
    return text, None


_TITLE_WORDS = re.compile(
    r"\b(engineer|developer|manager|director|analyst|scientist|designer|lead|"
    r"consultant|architect|specialist|coordinator|officer|president|vp|head|"
    r"intern|associate|administrator|accountant|recruiter|marketer|founder|"
    r"co-?founder|chairman|chairwoman|chair|chairperson|tutor|advisor|adviser|"
    r"technician|assistant|representative|owner|ceo|cto|cfo|coo)\b",
    re.I)


def _looks_like_title(text: str) -> bool:
    return bool(_TITLE_WORDS.search(text))


def _total_experience_years(entries: list[ExperienceEntry]) -> float | None:
    spans = []
    for e in entries:
        if e.start:
            s = _date_to_frac(e.start)
            en = _date_to_frac(e.end)
            if en >= s:
                spans.append((s, en))
    if not spans:
        return None
    # merge overlapping spans
    spans.sort()
    merged = [list(spans[0])]
    for s, en in spans[1:]:
        if s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], en)
        else:
            merged.append([s, en])
    return round(sum(en - s for s, en in merged), 1)


# ---------------------------------------------------------------- education

def _parse_education(lines: list[str],
                     sections: list[ResumeSection]) -> list[EducationEntry]:
    body, _ = _section_lines(lines, sections, "education")
    entries: list[EducationEntry] = []
    for ln in body:
        t = ln.strip()
        if not t:
            continue
        dm = DEGREE_RE.search(t)
        year = re.search(r"(?:19|20)\d{2}", t)
        if dm or year:
            entries.append(EducationEntry(
                degree=dm.group(0) if dm else None,
                year=year.group(0) if year else None, raw=t,
                institution=_guess_institution(t)))
        elif entries and not entries[-1].institution:
            entries[-1].institution = _guess_institution(t) or t
    return entries


def _guess_institution(text: str) -> str | None:
    m = re.search(r"([A-Z][\w.&' -]*(?:University|College|Institute|School)"
                  r"(?:\s+of\s+[A-Z][\w' -]+)?)", text)
    if m:
        return m.group(1).strip()
    return None


# ---------------------------------------------------------------- skills

def _parse_skills(lines: list[str], sections: list[ResumeSection],
                  full_text: str) -> list[str]:
    body, _ = _section_lines(lines, sections, "skills")
    listed: list[str] = []
    for ln in body:
        for part in re.split(r"[,•|;/·]|\s{3,}", BULLET_RE.sub("", ln)):
            p = part.strip().strip(":").strip()
            if p and len(p) < 40:
                # strip category prefixes like "Languages:"
                listed.append(p)
    # dedupe via canonical form but PRESERVE the user's original casing so
    # the rebuilt resume keeps its polish ("Python", "AWS" — not "python")
    found: dict[str, str] = {}
    for term in listed:
        canon = taxonomy.canonicalize(term) or term.lower()
        if canon not in found:
            found[canon] = term
    return list(found.values())


def _parse_certifications(lines: list[str],
                          sections: list[ResumeSection]) -> list[str]:
    body, _ = _section_lines(lines, sections, "certifications")
    certs = []
    for ln in body:
        t = BULLET_RE.sub("", ln).strip()
        if t:
            certs.append(t)
    return certs


# ---------------------------------------------------------------- preview

def _build_ats_preview(lines: list[str], sections: list[ResumeSection]) -> str:
    """Plain-text reading order as a typical ATS would store it."""
    out: list[str] = []
    for ln in lines:
        t = re.sub(r"[✦✪➤❖◆▪◦‣·•]", "-", ln).strip()
        if t:
            out.append(t)
    return "\n".join(out)


def _overall_confidence(sections: list[ResumeSection],
                        experience: list[ExperienceEntry],
                        contact: ContactInfo) -> float:
    score = 0.0
    if sections:
        score += 0.3 * min(len(sections) / 4, 1.0)
    if experience:
        dated = sum(1 for e in experience if e.start)
        score += 0.4 * (dated / len(experience))
    if contact.email:
        score += 0.15
    if contact.name:
        score += 0.15
    return round(min(score, 1.0), 2)


# ---------------------------------------------------------------- skill evidence

def find_skill_evidence(resume: ParsedResume, canon_skill: str) -> list[dict]:
    """Locate lines where a skill (or its synonyms) is actually demonstrated."""
    terms = taxonomy.synonyms_of(canon_skill) if taxonomy.canonicalize(
        canon_skill) else {canon_skill.lower()}
    evidence = []
    for i, ln in enumerate(resume.raw_text.splitlines()):
        low = ln.lower()
        for t in sorted(terms, key=len, reverse=True):
            if re.search(rf"(?<![\w+#]){re.escape(t)}(?![\w+])", low):
                section = _section_of_line(resume.sections, i)
                evidence.append({"text": ln.strip(), "section": section,
                                 "line": i, "term": t})
                break
    return evidence


def _section_of_line(sections: list[ResumeSection], line: int) -> str:
    for s in sections:
        if s.start_line <= line <= s.end_line:
            return s.name
    return "header"
