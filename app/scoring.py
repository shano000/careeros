"""Transparent 100-point scoring framework. Every subscore explains itself."""
from __future__ import annotations

import re

from .models import (FormatFlag, KeywordCategory, ParsedJob, ParsedResume,
                     RequirementLevel, RequirementMatch, ScoreReport, SubScore)
from . import integrity

WEIGHTS = {
    "parsing": 15.0,
    "required": 20.0,
    "skills": 15.0,
    "experience": 15.0,
    "achievements": 15.0,
    "responsibilities": 10.0,
    "readability": 5.0,
    "writing": 5.0,
}

METRIC_RE = re.compile(r"\d+(?:\.\d+)?\s*%|\$\s?\d|[0-9,]+\+?\s*(?:users|customers|"
                       r"clients|employees|people|engineers|requests|records|"
                       r"transactions|hours|days|weeks|months)|\b\d+x\b",
                       re.I)
ACTION_VERBS = {
    "led", "built", "designed", "launched", "reduced", "increased", "improved",
    "delivered", "developed", "implemented", "created", "managed", "migrated",
    "automated", "optimized", "negotiated", "grew", "scaled", "shipped",
    "drove", "established", "streamlined", "architected", "mentored", "owned",
}
WEAK_OPENERS = {"responsible", "duties", "worked", "helped", "assisted",
                "participated", "involved"}


def score(resume: ParsedResume, job: ParsedJob,
          matches: list[RequirementMatch]) -> ScoreReport:
    subs = [
        _parsing_subscore(resume),
        _required_subscore(matches),
        _skills_subscore(matches),
        _experience_subscore(resume, job, matches),
        _achievement_subscore(resume),
        _responsibility_subscore(resume, job),
        _readability_subscore(resume),
        _writing_subscore(resume),
    ]
    total = round(sum(s.points for s in subs), 1)

    mandatory = [m for m in matches
                 if m.requirement.level == RequirementLevel.MANDATORY]
    missing = [m.requirement.skill or m.requirement.text[:60]
               for m in mandatory if not m.matched]
    preferred = [m for m in matches
                 if m.requirement.level == RequirementLevel.PREFERRED]
    pref_cov = (sum(1 for m in preferred if m.matched) / len(preferred)
                if preferred else 1.0)

    all_flags = resume.format_flags + resume.integrity_flags
    risks = _risks(resume, job, matches, all_flags)

    return ScoreReport(
        total=total, subscores=subs,
        mandatory_pass=not missing, mandatory_missing=missing,
        preferred_coverage=round(pref_cov, 2),
        keyword_stuffing_risk=integrity.stuffing_risk(all_flags),
        risks=risks)


# ---------------------------------------------------------------- subscores

def _parsing_subscore(resume: ParsedResume) -> SubScore:
    max_pts = WEIGHTS["parsing"]
    penalty = 0.0
    details = []
    for f in resume.format_flags:
        if f.severity == "error":
            penalty += 4
            details.append(f"-4.0: {f.message}")
        elif f.severity == "warning":
            penalty += 1.5
            details.append(f"-1.5: {f.message}")
    pts = max(0.0, max_pts - penalty) * resume.parsing_confidence
    return SubScore(
        name="Parsing & format compatibility", points=round(pts, 1),
        max_points=max_pts,
        explanation=(f"Base {max_pts} minus format penalties "
                     f"({penalty:.1f}), scaled by parsing confidence "
                     f"{resume.parsing_confidence:.2f}."),
        details=details or ["No format issues detected."])


def _weighted_coverage(ms: list[RequirementMatch]) -> tuple[float, list[str]]:
    if not ms:
        return 1.0, ["No requirements in this group."]
    tot = sum(m.requirement.importance for m in ms)
    got = sum(m.requirement.importance * m.confidence for m in ms if m.matched)
    details = []
    for m in sorted(ms, key=lambda x: -x.requirement.importance)[:8]:
        mark = "✓" if m.matched else "✗"
        details.append(f"{mark} {m.requirement.skill or m.requirement.text[:50]} "
                       f"(importance {m.requirement.importance:.2f}"
                       + (f", via {m.method.value}" if m.matched else "") + ")")
    return (got / tot if tot else 1.0), details


def _required_subscore(matches: list[RequirementMatch]) -> SubScore:
    max_pts = WEIGHTS["required"]
    mand = [m for m in matches
            if m.requirement.level == RequirementLevel.MANDATORY]
    cov, details = _weighted_coverage(mand)
    return SubScore(
        name="Required qualification coverage", points=round(max_pts * cov, 1),
        max_points=max_pts,
        explanation=(f"Importance-weighted coverage of {len(mand)} mandatory "
                     f"requirement(s): {cov:.0%}."),
        details=details)


def _skills_subscore(matches: list[RequirementMatch]) -> SubScore:
    max_pts = WEIGHTS["skills"]
    rel = [m for m in matches if m.requirement.category in
           (KeywordCategory.HARD_SKILL, KeywordCategory.TOOL,
            KeywordCategory.METHODOLOGY, KeywordCategory.CERTIFICATION)]
    cov, details = _weighted_coverage(rel)
    return SubScore(
        name="Relevant skills alignment", points=round(max_pts * cov, 1),
        max_points=max_pts,
        explanation=(f"Importance-weighted coverage across {len(rel)} "
                     f"skill/tool/certification requirement(s): {cov:.0%}."),
        details=details)


def _experience_subscore(resume: ParsedResume, job: ParsedJob,
                         matches: list[RequirementMatch]) -> SubScore:
    max_pts = WEIGHTS["experience"]
    details = []
    pts = max_pts
    yrs_reqs = [m.requirement.years_required for m in matches
                if m.requirement.years_required]
    need = max(yrs_reqs) if yrs_reqs else None
    have = resume.total_experience_years
    if need and have is not None:
        if have >= need:
            details.append(f"✓ ~{have:.1f} yrs vs {need:.0f}+ required.")
        else:
            ratio = have / need
            pts *= max(ratio, 0.2)
            details.append(f"✗ ~{have:.1f} yrs vs {need:.0f}+ required "
                           f"({ratio:.0%} of requirement).")
        if need and have > need * 2.5:
            details.append("Note: substantially more experience than required "
                           "— possible overqualification signal.")
    elif have is None:
        pts *= 0.6
        details.append("Could not compute experience duration (missing dates).")
    else:
        details.append(f"~{have:.1f} yrs of dated experience; JD states no "
                       "explicit minimum.")
    return SubScore(
        name="Experience & seniority alignment", points=round(pts, 1),
        max_points=max_pts,
        explanation="Duration computed from merged, dated employment spans.",
        details=details)


def _achievement_subscore(resume: ParsedResume) -> SubScore:
    max_pts = WEIGHTS["achievements"]
    bullets = [b for e in resume.experience for b in e.bullets]
    if not bullets:
        return SubScore(name="Achievement strength & quantified impact",
                        points=0.0, max_points=max_pts,
                        explanation="No experience bullets found.",
                        details=[])
    quantified = sum(1 for b in bullets if METRIC_RE.search(b))
    strong = sum(1 for b in bullets
                 if b.split() and b.split()[0].lower().rstrip(",.")
                 in ACTION_VERBS)
    q_ratio, s_ratio = quantified / len(bullets), strong / len(bullets)
    pts = max_pts * (0.6 * q_ratio + 0.4 * s_ratio)
    return SubScore(
        name="Achievement strength & quantified impact", points=round(pts, 1),
        max_points=max_pts,
        explanation=(f"{quantified}/{len(bullets)} bullets contain metrics "
                     f"({q_ratio:.0%}); {strong}/{len(bullets)} open with a "
                     f"strong action verb ({s_ratio:.0%}). "
                     "Weighted 60% metrics / 40% verbs."),
        details=[])


def _responsibility_subscore(resume: ParsedResume, job: ParsedJob) -> SubScore:
    max_pts = WEIGHTS["responsibilities"]
    if not job.responsibilities:
        return SubScore(name="Responsibility alignment", points=max_pts,
                        max_points=max_pts,
                        explanation="JD lists no distinct responsibilities; "
                                    "no penalty applied.", details=[])
    resume_low = resume.raw_text.lower()
    covered, details = 0, []
    for r in job.responsibilities:
        content = [w for w in re.findall(r"[a-z]{4,}", r.lower())
                   if w not in integrity.STOPWORDS]
        if not content:
            continue
        hits = sum(1 for w in content if w in resume_low)
        ok = hits / len(content) >= 0.4
        covered += ok
        details.append(("✓ " if ok else "✗ ") + r[:70])
    ratio = covered / len(job.responsibilities)
    return SubScore(
        name="Responsibility alignment", points=round(max_pts * ratio, 1),
        max_points=max_pts,
        explanation=(f"{covered}/{len(job.responsibilities)} JD "
                     "responsibilities have vocabulary overlap ≥40% with the "
                     "resume."),
        details=details[:8])


def _readability_subscore(resume: ParsedResume) -> SubScore:
    max_pts = WEIGHTS["readability"]
    pts = max_pts
    details = []
    words = len(resume.raw_text.split())
    if words > 1100:
        pts -= 1.5
        details.append(f"-1.5: long resume (~{words} words); recruiters skim.")
    if words < 150:
        pts -= 2
        details.append(f"-2.0: very short resume (~{words} words).")
    if not resume.contact.name:
        pts -= 1
        details.append("-1.0: candidate name not clearly detected at top.")
    have = {s.name for s in resume.sections}
    for needed in ("summary", "skills"):
        if needed not in have:
            pts -= 0.5
            details.append(f"-0.5: no '{needed}' section for quick scanning.")
    return SubScore(
        name="Recruiter readability & clarity", points=round(max(pts, 0), 1),
        max_points=max_pts,
        explanation="Skim-friendliness: length, name visibility, standard "
                    "sections.",
        details=details or ["Skim-friendly structure."])


def _writing_subscore(resume: ParsedResume) -> SubScore:
    max_pts = WEIGHTS["writing"]
    bullets = [b for e in resume.experience for b in e.bullets]
    pts = max_pts
    details = []
    if bullets:
        weak = sum(1 for b in bullets
                   if b.split() and b.split()[0].lower() in WEAK_OPENERS)
        if weak:
            d = min(2.0, weak * 0.5)
            pts -= d
            details.append(f"-{d:.1f}: {weak} bullet(s) open with weak phrasing "
                           "('responsible for', 'helped', …).")
        long_b = sum(1 for b in bullets if len(b.split()) > 40)
        if long_b:
            d = min(1.5, long_b * 0.5)
            pts -= d
            details.append(f"-{d:.1f}: {long_b} bullet(s) exceed 40 words.")
        first_person = sum(1 for b in bullets
                           if re.match(r"^\s*(i|my|we)\b", b, re.I))
        if first_person:
            pts -= 0.5
            details.append(f"-0.5: {first_person} bullet(s) use first person.")
    return SubScore(
        name="Writing quality, brevity & consistency",
        points=round(max(pts, 0), 1), max_points=max_pts,
        explanation="Bullet openers, bullet length, and voice consistency.",
        details=details or ["No writing-quality issues detected."])


# ---------------------------------------------------------------- risks

def _risks(resume: ParsedResume, job: ParsedJob,
           matches: list[RequirementMatch],
           flags: list[FormatFlag]) -> list[str]:
    risks = []
    codes = {f.code for f in flags}
    if "hidden_text" in codes:
        risks.append("Hidden/white text present — high rejection risk.")
    if "prompt_injection" in codes:
        risks.append("Adversarial instruction text detected in document.")
    if "jd_plagiarism" in codes:
        risks.append("Verbatim job-description text detected in resume.")
    if not resume.contact.email:
        risks.append("Missing contact email — application cannot proceed.")
    mand_missing = [m for m in matches if not m.matched
                    and m.requirement.level == RequirementLevel.MANDATORY]
    if mand_missing:
        risks.append(f"{len(mand_missing)} mandatory requirement(s) without "
                     "resume evidence — see gap analysis.")
    if resume.total_experience_years is None:
        risks.append("Employment dates could not be read; ATS may compute "
                     "0 years of experience.")
    return risks
