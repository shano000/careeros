"""Resume optimization engine — truthful, evidence-grounded suggestions.

Every suggestion carries provenance (source evidence), a verification status,
and a priority. Metrics are NEVER invented: bullets lacking numbers get a
'metric opportunity' flag with a targeted question, and only a non-quantified
rewrite is proposed until the user confirms a figure.
"""
from __future__ import annotations

import re

from . import taxonomy
from .models import (Gap, GapType, ParsedJob, ParsedResume, RequirementLevel,
                     RequirementMatch, Suggestion, SuggestionPriority,
                     VerificationStatus)
from .scoring import ACTION_VERBS, METRIC_RE, WEAK_OPENERS

METRIC_QUESTIONS = [
    (re.compile(r"\b(users?|customers?|clients?)\b", re.I),
     "Approximately how many users/customers were affected?"),
    (re.compile(r"\b(team|engineers?|reports?|staff)\b", re.I),
     "How large was the team?"),
    (re.compile(r"\b(time|faster|latency|deploy|speed|process)\b", re.I),
     "How much time did this save, or by what percentage did speed improve?"),
    (re.compile(r"\b(cost|budget|revenue|sales|spend)\b", re.I),
     "What budget, revenue, or cost value was involved?"),
    (re.compile(r"\b(improv|increas|reduc|grow|optimiz)", re.I),
     "What percentage improvement occurred?"),
]
DEFAULT_QUESTION = ("What measurable result (%, $, time, volume, team size) "
                    "can you attach to this?")

# example templates paired with METRIC_QUESTIONS ([brackets] = placeholders
# the user must replace with real facts; nothing is invented)
METRIC_EXAMPLES = [
    "…supporting [N] users/customers, e.g. 'serving [25,000] monthly users'",
    "…leading a team of [N], e.g. 'coordinating [4] engineers'",
    "…cutting [task] time by [N]%, e.g. 'reducing deploy time from [45min] "
    "to [10min]'",
    "…managing a [$N] budget / generating [$N], e.g. 'saving [$120K]/year'",
    "…improving [metric] by [N]%, e.g. 'increasing accuracy by [18]%'",
]
DEFAULT_EXAMPLE = ("…achieving [real, verifiable result], e.g. 'reducing "
                   "errors by [N]%' or 'serving [N] customers'")


def suggest(resume: ParsedResume, job: ParsedJob,
            matches: list[RequirementMatch],
            gaps: list[Gap]) -> list[Suggestion]:
    out: list[Suggestion] = []
    out += _terminology_suggestions(matches)
    out += _implied_skill_suggestions(resume, job)
    out += _gap_surfacing_suggestions(gaps)
    out += _bullet_suggestions(resume)
    out += _role_bullet_suggestions(resume, job)
    out += _structure_suggestions(resume, job)
    return out


# ------------------------------------------------ role bullet templates

_STRONG_VERB_BY_THEME = [
    (re.compile(r"lead|mentor|manage|own|coordinat|oversee", re.I),
     "Led"),
    (re.compile(r"design|architect|build|develop|implement|create", re.I),
     "Built"),
    (re.compile(r"improve|optimi|reduce|increase|scal|streamlin", re.I),
     "Improved"),
    (re.compile(r"operat|maintain|monitor|support|reliab", re.I),
     "Operated"),
    (re.compile(r"analy|report|research|model|forecast", re.I),
     "Analyzed"),
]


def _theme_verb(text: str) -> str:
    for pat, verb in _STRONG_VERB_BY_THEME:
        if pat.search(text):
            return verb
    return "Delivered"


def _role_bullet_suggestions(resume: ParsedResume,
                             job: ParsedJob) -> list[Suggestion]:
    """Propose bullet/role-description TEMPLATES for a position, grounded in
    the job's own responsibilities. These are fill-in templates with
    [bracketed] placeholders — never fabricated accomplishments. Aimed at
    positions that are thin on bullets."""
    if not job.responsibilities:
        return []
    out = []
    resps = job.responsibilities[:6]
    # focus on the two most recent roles, prioritising thinly-described ones
    targets = sorted(resume.experience,
                     key=lambda e: (len(e.bullets), -( _rank(e.start))))[:2]
    for e in targets:
        role = " ".join(x for x in (e.title, e.company) if x) or "this role"
        existing = " ".join(e.bullets).lower()
        picked = 0
        for resp in resps:
            theme = re.sub(r"^\W+", "", resp).strip().rstrip(".")
            key = " ".join(re.findall(r"[a-z]{4,}", theme.lower())[:3])
            if key and key.split()[0] in existing:
                continue                       # already covered by a bullet
            verb = _theme_verb(theme)
            template = (f"{verb} [what you did] to {theme[0].lower()+theme[1:]}"
                        f", [scale/scope], achieving [measurable result].")
            out.append(Suggestion(
                original=None, proposed=template,
                reason=(f"Suggested bullet for {role}: this position could "
                        f"show impact on '{theme[:60]}', a responsibility this "
                        "job emphasises. Replace every [bracket] with your "
                        "real work — nothing here is assumed to be true."),
                requirement_addressed=theme[:80],
                priority=SuggestionPriority.OPTIONAL,
                verification=VerificationStatus.NEEDS_CONFIRMATION,
                metric_opportunity=True,
                metric_question=("Did you do this? If so, with what tools, at "
                                 "what scale, and with what result?"),
                example=f"Template: \"{template}\"",
                estimated_score_effect=("+ responsibility alignment once "
                                        "filled with real, truthful detail."),
            ))
            picked += 1
            if picked >= 2:
                break
    return out


def _rank(start: str | None) -> float:
    if not start:
        return 0.0
    try:
        y, m = start.split("-")
        return int(y) + int(m) / 12
    except Exception:
        return 0.0


# ------------------------------------------------ implied skills

def _implied_skill_suggestions(resume: ParsedResume,
                               job: ParsedJob) -> list[Suggestion]:
    """Skills demonstrated inside the user's own experience/project text but
    absent from the Skills section. Truthful by construction: the evidence is
    the user's own resume line, quoted verbatim."""
    from .resume_parser import find_skill_evidence
    listed = {taxonomy.canonicalize(s) or s.lower() for s in resume.skills}
    jd_skills = {r.skill for r in job.requirements if r.skill}
    # role-header lines (company | title | dates) must not imply skills —
    # a company named 'Northlight Analytics' does not imply data analysis
    header_lines = {e.source_lines[0] for e in resume.experience}
    out = []
    for canon in taxonomy.SYNONYMS:
        if canon in listed or canon in taxonomy.SOFT_SKILLS:
            continue
        ev = [e for e in find_skill_evidence(resume, canon)
              if e["section"] in ("experience", "projects")
              and e["line"] not in header_lines]
        if not ev:
            continue
        relevant = canon in jd_skills
        out.append(Suggestion(
            original=None,
            proposed=f"Add '{canon}' to your Skills section.",
            reason=((f"This role needs '{canon}', and you already demonstrate "
                     f"it in your {ev[0]['section']} — but it is missing from "
                     "your Skills list, so keyword search may miss it. Add it."
                     if relevant else
                     f"'{canon}' is demonstrated in your own "
                     f"{ev[0]['section']} text but missing from the Skills "
                     "list, so skills-extraction may miss it.")),
            source_evidence=ev[0]["text"][:160],
            requirement_addressed=(canon if relevant else None),
            priority=(SuggestionPriority.ESSENTIAL if relevant
                      else SuggestionPriority.OPTIONAL),
            verification=VerificationStatus.VERIFIED,
            example=(f"Example — Skills line gains: \"…, {canon}\" "
                     f"(implied by: \"{ev[0]['text'][:80]}\")"),
            add_skill=canon,
            estimated_score_effect=("+ skills-alignment subscore"
                                    if relevant else
                                    "Improves skills-extraction coverage.")))
    return out


# ------------------------------------------------ terminology alignment

def _terminology_suggestions(matches: list[RequirementMatch]) -> list[Suggestion]:
    out = []
    for m in matches:
        if not m.matched or not m.requirement.skill:
            continue
        if m.method.value in ("synonym", "acronym", "fuzzy") and m.evidence:
            jd_term = m.requirement.skill
            resume_term = m.matched_term or ""
            if jd_term.lower() == (resume_term or "").lower():
                continue
            ev = m.evidence[0]
            # include both forms — exact-match search finds either
            proposed = _augment_term(ev.text, resume_term, jd_term)
            if proposed == ev.text:
                continue
            out.append(Suggestion(
                original=ev.text, proposed=proposed,
                reason=(f"The job posting uses '{jd_term}'; your resume says "
                        f"'{resume_term}'. Keyword search may miss the "
                        "variant. Showing both forms preserves truth and "
                        "improves findability."),
                requirement_addressed=m.requirement.text[:80],
                source_evidence=ev.text,
                priority=(SuggestionPriority.ESSENTIAL
                          if m.requirement.level == RequirementLevel.MANDATORY
                          else SuggestionPriority.PREFERRED),
                verification=VerificationStatus.REWORDED,
                example=f"Example: \"{proposed}\"",
                role_criteria=(f"Role criteria ({m.requirement.level.value}): "
                               f"{m.requirement.evidence[:120]}"),
                estimated_score_effect=("Raises match confidence for this "
                                        "requirement to exact (1.0).")))
    return out


def _augment_term(text: str, present: str, jd_term: str) -> str:
    """'AWS' -> 'Amazon Web Services (AWS)' style augmentation, done once."""
    if jd_term.lower() in text.lower():
        return text
    pat = re.compile(rf"(?<![\w+#])({re.escape(present)})(?![\w+])", re.I)
    longer, shorter = ((jd_term, present) if len(jd_term) >= len(present)
                       else (present, jd_term))
    return pat.sub(f"{longer} ({shorter})", text, count=1)


# ------------------------------------------------ gap surfacing

def _gap_surfacing_suggestions(gaps: list[Gap]) -> list[Suggestion]:
    out = []
    for g in gaps:
        if g.gap_type == GapType.ADDRESSABLE and g.adjacent_evidence:
            ev = g.adjacent_evidence[0]
            skill = g.requirement.skill or g.requirement.text[:40]
            out.append(Suggestion(
                original=ev.text,
                proposed=(f"[Move/strengthen] Reference '{skill}' inside a "
                          f"work-experience achievement bullet, e.g. extend an "
                          f"existing bullet where you actually used it."),
                reason=g.explanation,
                requirement_addressed=g.requirement.text[:80],
                source_evidence=ev.text,
                priority=(SuggestionPriority.ESSENTIAL
                          if g.requirement.level == RequirementLevel.MANDATORY
                          else SuggestionPriority.PREFERRED),
                verification=VerificationStatus.NEEDS_CONFIRMATION,
                metric_opportunity=False,
                example=(f"Example: \"Built [feature/system] using "
                         f"{g.requirement.skill or '[the required skill]'} "
                         f"to [outcome], [scope: N users/services/records]\" "
                         "— fill brackets with your real work."),
                role_criteria=(f"Role criteria ({g.requirement.level.value}): "
                               f"{g.requirement.evidence[:120]}"),
                estimated_score_effect=("Moves evidence into the experience "
                                        "section, lifting match confidence "
                                        "and recruiter scannability.")))
        elif g.gap_type == GapType.TRANSFERABLE:
            out.append(Suggestion(
                original=None,
                proposed=g.recommended_action,
                reason=g.explanation,
                requirement_addressed=g.requirement.text[:80],
                source_evidence="; ".join(e.text for e in
                                          g.adjacent_evidence[:2]) or None,
                priority=SuggestionPriority.OPTIONAL,
                verification=VerificationStatus.NEEDS_CONFIRMATION,
                example=(f"Example (only if true): \"[adjacent skill you "
                         f"have] ([N] yrs); currently learning "
                         f"{g.requirement.skill}\" — never list "
                         f"'{g.requirement.skill}' itself without real "
                         "experience."),
                role_criteria=(f"Role criteria ({g.requirement.level.value}): "
                               f"{g.requirement.evidence[:120]}"),
                estimated_score_effect="Partial credit via transferable "
                                       "skills; does not claim the missing "
                                       "skill."))
    return out


# ------------------------------------------------ bullet rewriting

def _bullet_suggestions(resume: ParsedResume) -> list[Suggestion]:
    out = []
    for e in resume.experience:
        for b in e.bullets:
            words = b.split()
            if not words:
                continue
            first = words[0].lower().rstrip(",.")
            has_metric = bool(METRIC_RE.search(b))
            weak = first in WEAK_OPENERS
            if weak:
                rewritten = _strip_weak_opener(b)
                out.append(Suggestion(
                    original=b, proposed=rewritten,
                    reason=("Opens with weak phrasing. Leading with the "
                            "action verb is stronger for both recruiters and "
                            "keyword extraction. Facts unchanged."),
                    source_evidence=b,
                    priority=SuggestionPriority.PREFERRED,
                    verification=VerificationStatus.REWORDED,
                    example=f"Example: \"{rewritten}\"",
                    estimated_score_effect="+ writing-quality subscore."))
            if not has_metric:
                out.append(Suggestion(
                    original=b, proposed=b,  # unchanged until user confirms
                    reason=("Metric opportunity — user confirmation required. "
                            "No number will be added until you supply one; "
                            "the un-quantified version stands meanwhile."),
                    source_evidence=b,
                    priority=SuggestionPriority.OPTIONAL,
                    verification=VerificationStatus.NEEDS_CONFIRMATION,
                    metric_opportunity=True,
                    metric_question=_question_for(b),
                    example=_example_for(b),
                    estimated_score_effect=("+ achievement subscore once a "
                                            "real metric is confirmed.")))
    return out


def _strip_weak_opener(b: str) -> str:
    patterns = [
        (re.compile(r"^responsible for\s+", re.I), ""),
        (re.compile(r"^duties included\s+", re.I), ""),
        (re.compile(r"^worked (?:on|with)\s+", re.I), ""),
        (re.compile(r"^helped (?:to\s+)?", re.I), ""),
        (re.compile(r"^assisted (?:with|in)\s+", re.I), ""),
        (re.compile(r"^participated in\s+", re.I), ""),
        (re.compile(r"^involved in\s+", re.I), ""),
    ]
    s = b
    for pat, rep in patterns:
        s = pat.sub(rep, s)
    if s and s != b:
        # verb-ify leading gerund where obvious: 'managing X' -> 'Managed X'
        m = re.match(r"^([a-z]+)ing\b", s, re.I)
        if m:
            stem = m.group(1)
            s = re.sub(r"^[a-z]+ing\b",
                       stem.capitalize() + ("d" if stem.endswith("e")
                                            else "ed"), s, count=1, flags=re.I)
        else:
            s = s[0].upper() + s[1:]
    return s if s else b


def _question_for(bullet: str) -> str:
    for pat, q in METRIC_QUESTIONS:
        if pat.search(bullet):
            return q
    return DEFAULT_QUESTION


def _example_for(bullet: str) -> str:
    for i, (pat, _q) in enumerate(METRIC_QUESTIONS):
        if pat.search(bullet):
            return f"Example: \"{bullet.rstrip('.')}\" {METRIC_EXAMPLES[i]}"
    return f"Example: \"{bullet.rstrip('.')}\" {DEFAULT_EXAMPLE}"


# ------------------------------------------------ structure

def _structure_suggestions(resume: ParsedResume, job: ParsedJob) -> list[Suggestion]:
    out = []
    have = {s.name for s in resume.sections}
    if "summary" not in have and job.title:
        out.append(Suggestion(
            original=None,
            proposed=(f"Add a 2–3 line professional summary targeting "
                      f"'{job.title}', built only from achievements already "
                      "in your resume."),
            reason="A targeted summary lets a 6-second scan establish fit; "
                   "most recruiters read it first.",
            priority=SuggestionPriority.PREFERRED,
            verification=VerificationStatus.NEEDS_CONFIRMATION,
            example=_summary_example(resume, job),
            estimated_score_effect="+ readability subscore."))
    if "skills" not in have:
        out.append(Suggestion(
            original=None,
            proposed="Add a 'Skills' section listing only skills that appear "
                     "in (or are supported by) your experience.",
            reason="A dedicated skills section improves ATS skills extraction "
                   "and recruiter scanning.",
            priority=SuggestionPriority.PREFERRED,
            verification=VerificationStatus.NEEDS_CONFIRMATION,
            estimated_score_effect="+ readability and skills-extraction."))
    return out


# ------------------------------------------------ tailored resume build

# Top 3 ATS-safe layouts. All single-column, standard headings; they differ
# only in section ORDER (what the reader/parser encounters first).
LAYOUTS: dict[str, dict] = {
    "chronological": {
        "label": "Reverse-Chronological (classic)",
        "order": ["summary", "experience", "skills", "education",
                  "certifications"],
        "description": ("Experience first. The safest, most widely parsed "
                        "format; best when your recent titles closely match "
                        "the target role."),
    },
    "hybrid": {
        "label": "Hybrid / Combination (skills-forward)",
        "order": ["summary", "skills", "experience", "certifications",
                  "education"],
        "description": ("Skills block before experience. Best for career "
                        "changers or when the JD is keyword-heavy and your "
                        "titles don't say it all."),
    },
    "technical": {
        "label": "Technical (skills + certifications first)",
        "order": ["summary", "skills", "certifications", "experience",
                  "education"],
        "description": ("Technical skills and certifications up top. Best "
                        "for engineering, data, security, and IT roles "
                        "where stack match is screened first."),
    },
}

_TECH_TITLE_RE = None


def recommend_layout(job: ParsedJob) -> str:
    """Deterministic recommendation with a stated reason."""
    import re as _re
    title = (job.title or "").lower()
    if _re.search(r"engineer|developer|data|devops|security|sre|scientist|"
                  r"architect|analyst|it\b", title):
        return "technical"
    hard = len(job.keywords.get("hard_skill", []))
    if hard >= 6:
        return "hybrid"
    return "chronological"


def build_ats_resume(resume: ParsedResume, job: ParsedJob,
                     approved: list[Suggestion],
                     layout: str = "chronological") -> str:
    """Assemble the ATS-optimized plain version from parsed data plus
    APPROVED suggestions only. Layout controls section order; content is
    identical and truthful across layouts."""
    if layout not in LAYOUTS:
        layout = "chronological"
    _bullet_pref = re.compile(r"^\s*[-•*▪◦‣·]\s*")

    def norm(t: str) -> str:
        return _bullet_pref.sub("", t).strip()

    repl = {norm(s.original): norm(s.proposed) for s in approved
            if s.original and s.proposed and norm(s.original) != norm(s.proposed)}
    added_skills = [taxonomy.display_name(s.add_skill) for s in approved
                    if s.add_skill and s.add_skill.lower() not in
                    {x.lower() for x in resume.skills}]

    def fix(text: str) -> str:
        return repl.get(norm(text), text)

    L: list[str] = []
    c = resume.contact
    if c.name:
        L.append(c.name.upper())
    contact_bits = [b for b in (c.location, c.phone, c.email, c.linkedin) if b]
    if contact_bits:
        L.append(" | ".join(contact_bits))
    L.append("")

    sections = {
        "summary": _render_summary(resume, fix),
        "skills": _render_skills(resume, fix, layout, added_skills),
        "experience": _render_experience(resume, fix),
        "education": _render_education(resume, fix),
        "certifications": _render_certifications(resume, fix),
    }
    for name in LAYOUTS[layout]["order"]:
        block = sections[name]
        if block:
            L.extend(block)
            L.append("")
    # extra sections (projects, awards, volunteer, publications, languages)
    # always included so no detail from the original resume is lost
    _EXTRA_HEADINGS = {"projects": "PROJECTS", "awards": "AWARDS & HONORS",
                       "volunteer": "VOLUNTEER EXPERIENCE",
                       "publications": "PUBLICATIONS",
                       "languages": "LANGUAGES"}
    for key, head in _EXTRA_HEADINGS.items():
        body = resume.extra_sections.get(key)
        if body:
            L.append(head)
            for ln in body:
                L.append(f"- {fix(ln)}" if key != "languages" else fix(ln))
            L.append("")
    return "\n".join(L).strip() + "\n"


def _section_text(resume: ParsedResume, name: str) -> list[str]:
    for s in resume.sections:
        if s.name == name:
            lines = resume.raw_text.splitlines()[s.start_line + 1:
                                                 s.end_line + 1]
            return [l.strip() for l in lines if l.strip()]
    return []


def _render_summary(resume: ParsedResume, fix) -> list[str]:
    body = _section_text(resume, "summary")
    if not body:
        return []
    return ["PROFESSIONAL SUMMARY"] + [fix(l) for l in body]


def _render_skills(resume: ParsedResume, fix, layout: str,
                   added_skills: list[str] | None = None) -> list[str]:
    skills = list(resume.skills) + list(added_skills or [])
    if not skills:
        return []
    head = "TECHNICAL SKILLS" if layout == "technical" else "SKILLS"
    return [head, ", ".join(fix(s) for s in skills)]


def _render_experience(resume: ParsedResume, fix) -> list[str]:
    if not resume.experience:
        return []
    out = ["EXPERIENCE"]
    for e in resume.experience:
        hdr = " — ".join(x for x in (e.title, e.company) if x)
        dates = f"  ({e.start} – {e.end or 'Present'})" if e.start else ""
        out.append((hdr or e.raw) + dates)
        for b in e.bullets:
            out.append(f"- {fix(b)}")
        out.append("")
    if out and out[-1] == "":
        out.pop()
    return out


def _render_education(resume: ParsedResume, fix) -> list[str]:
    if not resume.education:
        return []
    return ["EDUCATION"] + [fix(ed.raw) for ed in resume.education]


def _render_certifications(resume: ParsedResume, fix) -> list[str]:
    if not resume.certifications:
        return []
    return ["CERTIFICATIONS"] + [f"- {fix(ct)}"
                                 for ct in resume.certifications]


def _summary_example(resume: ParsedResume, job: ParsedJob) -> str:
    yrs = (f"{resume.total_experience_years:.0f}+ years"
           if resume.total_experience_years else "[N] years")
    top = ", ".join(resume.skills[:4]) if resume.skills else "[your key skills]"
    role = job.title or "[target role]"
    return (f"Example (from your own resume facts): \"{role} candidate with "
            f"{yrs} of experience in {top}; [one quantified achievement "
            f"already on your resume].\"")


# ------------------------------------------------ recruiter simulation

def recruiter_view(resume: ParsedResume, job: ParsedJob,
                   matches: list[RequirementMatch]) -> dict:
    c = resume.contact
    top_matched = [m.requirement.skill for m in matches
                   if m.matched and m.requirement.skill][:6]
    achievements = [b for e in resume.experience for b in e.bullets
                    if METRIC_RE.search(b)][:3]
    six = {
        "name_visible": bool(c.name),
        "target_role_signal": bool(job.title and job.title.lower()
                                   in resume.raw_text.lower())
        or any((e.title or "").lower() in (job.title or "").lower()
               for e in resume.experience if e.title),
        "top_skills_visible": top_matched,
        "location_visible": bool(c.location),
        "contact_visible": bool(c.email),
    }
    thirty = {
        "years_experience": resume.total_experience_years,
        "career_progression": [
            f"{e.title or '?'} @ {e.company or '?'} "
            f"({e.start or '?'}–{e.end or 'present'})"
            for e in resume.experience],
        "education": [ed.raw for ed in resume.education],
        "certifications": resume.certifications,
    }
    why = _why_interview(resume, matches, achievements)
    return {"six_second_scan": six, "thirty_second_scan": thirty,
            "two_minute_scan": {"quantified_achievements": achievements},
            "why_interview": why}


def _why_interview(resume: ParsedResume, matches: list[RequirementMatch],
                   achievements: list[str]) -> str:
    matched = [m.requirement.skill for m in matches
               if m.matched and m.requirement.skill]
    parts = []
    if matched:
        parts.append("Demonstrates required skills: "
                     + ", ".join(dict.fromkeys(matched))[:200] + ".")
    if resume.total_experience_years:
        parts.append(f"~{resume.total_experience_years:.0f} years of dated "
                     "experience.")
    if achievements:
        parts.append("Quantified impact on record: "
                     + " | ".join(a[:90] for a in achievements[:2]))
    if not parts:
        return ("Insufficient verified evidence to build an interview case — "
                "strengthen the resume first.")
    return " ".join(parts) + " (Based only on statements present in the "\
                             "candidate's own resume.)"
