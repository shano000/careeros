"""ResumeIQ standards applied to CareerOS drafts.

A tailored draft is rendered exactly as it will be exported, re-read by the
ResumeIQ analyzer, and checked against plain-language standards. The same
analyzer powers the Resume Studio, so both tools hold resumes to one bar.
Nothing here writes resume content; see `evidence_backed_fixes` for the only
changes CareerOS may apply on its own.
"""
from __future__ import annotations

import re

from . import document, guidelines, pipeline

# Subscore names produced by app.scoring, mapped to the plain-language areas
# shown in ResumeIQ.
AREA = {
    "Parsing & format compatibility": "Can software read it?",
    "Required qualification coverage": "Must-have requirements",
    "Relevant skills alignment": "Skills match",
    "Experience & seniority alignment": "Experience level",
    "Achievement strength & quantified impact": "Results & numbers",
    "Responsibility alignment": "Matches the day-to-day work",
    "Recruiter readability & clarity": "Easy to skim",
    "Writing quality, brevity & consistency": "Writing style",
}

ATS_FIELD = {
    "phone": "Add your phone number",
    "email": "Add your email address",
    "education section": "Add an Education section",
    "experience section": "Add an Experience section",
    "skills section": "Add a Skills section",
    "name": "Put your full name on the first line",
    "dates": "Add start and end dates to each job",
}


def _ratio(sub: dict) -> float:
    return sub["points"] / sub["max_points"] if sub["max_points"] else 1.0


def standards(a: dict) -> list[dict]:
    """Pass/fail checks with a plain fix for each. `a` is AnalysisResult.model_dump()."""
    subs = {s["name"]: s for s in a["score"]["subscores"]}
    six = (a.get("recruiter_view") or {}).get("six_second_scan", {})
    quant = (a.get("recruiter_view") or {}).get("two_minute_scan", {}).get("quantified_achievements", [])
    reps = a.get("ats_reports") or []
    ats_avg = round(sum(r["score"] for r in reps) / len(reps)) if reps else 0
    missing = sorted({m for r in reps for m in r.get("missing_fields", [])})
    c = a["resume"]["contact"]
    contact_missing = [k for k, v in (("email", c.get("email")), ("phone", c.get("phone")), ("city and state", c.get("location"))) if not v]
    r = lambda name: _ratio(subs[name]) if name in subs else 1.0
    out = [
        dict(id="ats", label="Hiring software can read it", ok=ats_avg >= 90 and not missing,
             detail=f"{ats_avg}/100 across common systems",
             fix="; ".join(ATS_FIELD.get(m, "Add " + m) for m in missing) or "Keep one column and standard headings."),
        dict(id="contact", label="Contact basics are complete", ok=not contact_missing,
             detail="Email, phone and location" if not contact_missing else "Missing: " + ", ".join(contact_missing),
             fix="Add your " + " and ".join(contact_missing) + " under your name." if contact_missing else ""),
        dict(id="must", label="All must-have requirements are shown", ok=a["score"]["mandatory_pass"],
             detail="All shown" if a["score"]["mandatory_pass"] else "Not shown: " + ", ".join(a["score"]["mandatory_missing"][:5]),
             fix="Add each one you genuinely have, in Skills and in a bullet that shows you using it. Don't claim the rest."),
        dict(id="role", label="It's clear which job you're aiming for", ok=bool(six.get("target_role_signal")) or a.get("_role_named", False),
             detail="", fix="Name the role in your summary, e.g. the job title from the posting."),
        dict(id="skills", label="Skills match the posting's wording", ok=r("Relevant skills alignment") >= 0.8,
             detail=f"{round(r('Relevant skills alignment') * 100)}% of the posting's skills shown",
             fix="Use the posting's exact words for skills you genuinely have."),
        dict(id="results", label="Results are backed by numbers", ok=len(quant) >= 2,
             detail=f"{len(quant)} bullet(s) with a number",
             fix="Where it's true, add how many, how much or how fast to your strongest bullets."),
        dict(id="duties", label="Bullets reflect the day-to-day work", ok=r("Responsibility alignment") >= 0.6,
             detail=f"{round(r('Responsibility alignment') * 100)}% of listed duties covered",
             fix="If you've done similar work, describe it using similar words to the posting."),
        dict(id="writing", label="Bullets start strong and read cleanly", ok=r("Writing quality, brevity & consistency") >= 0.8,
             detail="", fix="Start with an action verb; avoid “I” and “Responsible for”; keep bullets to 1–2 lines."),
        dict(id="skim", label="Easy to skim", ok=r("Recruiter readability & clarity") >= 0.8,
             detail="", fix="Keep a 2–3 line summary at the top and stay within 1–2 pages."),
    ]
    return out


def measure(doc: document.ResumeDoc, job: dict) -> dict:
    """Score the draft exactly as it renders for export."""
    text = document.to_text(document.render_lines(doc))
    a = pipeline.analyze_text(text, job["description"], job["title"]).model_dump(mode="json")
    a["_role_named"] = bool(clean_title(job["title"])) and clean_title(job["title"]).lower() in (doc.headline + " " + doc.summary).lower()
    checks = standards(a)
    guide = guidelines.summary(guidelines.check(doc, doc.template))
    return dict(
        score=round(a["score"]["total"], 1),
        areas=[dict(name=AREA.get(s["name"], s["name"]), points=s["points"], max_points=s["max_points"]) for s in a["score"]["subscores"]],
        standards=checks,
        met=sum(c["ok"] for c in checks), total=len(checks),
        guidelines=guide,
        suggestions=a["suggestions"],
        _analysis=a,
    )


def clean_title(title: str) -> str:
    """'Software Engineer, Agents for Good (Remote) - II' -> 'Software Engineer'."""
    t = re.split(r"\s[-–—|/]\s|,|\(|:", title or "")[0]
    t = re.sub(r"\b(I{1,3}|IV|Sr\.?|Jr\.?)$", "", t.strip()).strip()
    return t


ACRONYMS = {"llm": "Large language models", "rag": "Retrieval-augmented generation", "crm": "Customer relationship management",
            "nlp": "Natural language processing", "etl": "Extract, transform, load", "ml": "Machine learning",
            "ai": "Artificial intelligence", "ci/cd": "Continuous integration and delivery", "sre": "Site reliability engineering"}


def summary(m: dict) -> dict:
    """Storage-friendly view (drops the raw analysis)."""
    return {k: v for k, v in m.items() if not k.startswith("_") and k != "suggestions"}


def display_skill(skill: str, *texts: str) -> str:
    """Use the casing the posting or resume uses ("CRM", "PyTorch"), not the
    analyzer's lowercase key."""
    long = ACRONYMS.get(skill.lower())
    if long:
        # LinkedIn's ATS advice: spell an acronym out once, so both forms match.
        return f"{long} ({skill.upper()})"
    for t in texts:
        m = re.search(r"(?<!\w)" + re.escape(skill) + r"(?!\w)", t or "", re.I)
        if m and m.group(0) != m.group(0).lower():
            return m.group(0)
    if len(skill) <= 4 and skill.isalpha():
        return skill.upper()
    return skill[:1].upper() + skill[1:]


def evidence_backed_fixes(m: dict, doc: document.ResumeDoc, relevance, job_text: str = "") -> list[dict]:
    """ResumeIQ fixes CareerOS may apply without asking: adding a skill that a
    bullet on this draft already demonstrates and that matters for this job.
    Rewording and numbers always need the user."""
    text = document.to_text(document.render_lines(doc)).lower()
    have = {s.lower() for s in doc.skills}
    out = []
    for s in m["suggestions"]:
        skill = s.get("add_skill")
        ev = (s.get("source_evidence") or "").lstrip("-• ").strip()
        long = ACRONYMS.get((skill or "").lower(), "").lower()
        if not skill or skill.lower() in have or (long and any(long in h for h in have)) or not ev or ev.lower()[:60] not in text:
            continue
        if s.get("verification") != "verified":
            continue
        if not (s.get("requirement_addressed") or relevance(skill) > 0):
            continue
        out.append(dict(skill=display_skill(skill, job_text, document.to_text(document.render_lines(doc))), evidence=ev, reason="Shown in your bullet but missing from Skills"))
    return out


def fix_kind(s: dict) -> str:
    p = s.get("proposed") or ""
    if s.get("add_skill"):
        return "skills"
    if p.startswith("[Move") or "weakly presented" in (s.get("reason") or ""):
        return "visibility"
    if re.search(r"\[[^\]]+\]", p):
        return "bullets"
    if s.get("metric_opportunity"):
        return "numbers"
    if s.get("verification") == "reworded":
        return "wording"
    if "summary" in p.lower() and not s.get("original"):
        return "summary"
    return "other"


def _short(t: str, n: int = 70) -> str:
    t = re.sub(r"\s+", " ", t or "").strip()
    if len(t) <= n:
        return t
    cut = t[:n]
    return cut[: cut.rfind(" ") if cut.rfind(" ") > n * 0.6 else n] + "…"


def plain_fix(s: dict) -> dict:
    """Title and reason in the same plain language ResumeIQ shows."""
    kind = fix_kind(s)
    p = re.sub(r"^\[[^\]]*\]\s*", "", s.get("proposed") or "")
    reason = (s.get("reason") or "")
    reason = re.sub(r"Metric opportunity — user confirmation required\.\s*", "", reason)
    reason = reason.replace("No number will be added until you supply one; the un-quantified version stands meanwhile.",
                            "We won’t add a number unless you type one.")
    reason = (reason.replace("skills-extraction", "resume scanners").replace("keyword search", "recruiter searches")
              .replace("matched via non-exact terminology", "worded differently from the posting")
              .replace("weakly presented", "easy to miss").replace(" JD ", " job posting "))
    if kind == "skills":
        title = f"Add “{s['add_skill']}” to your Skills"  # caller passes display casing
    elif kind == "numbers":
        title = "Add a measurable result to this bullet"
    elif kind == "visibility":
        m = re.search(r"'([^']+)'", p)
        title = f"Mention “{_short(m.group(1) if m else s.get('requirement_addressed') or '', 60)}” in a bullet"
    elif kind == "bullets":
        m = re.search(r"impact on '([^']+)'", reason)
        title = "Consider a bullet about: " + _short(m.group(1) if m else p, 80)
        if m:
            who = re.search(r"Suggested bullet for (.+?):", reason)
            reason = f"The job lists “{_short(m.group(1), 80)}” as a duty. If you’ve done similar work{(' as ' + who.group(1)) if who else ''}, add a bullet about it."
    elif kind == "wording":
        title = "Stronger wording for this bullet"
    elif kind == "summary":
        title = "Add a short summary at the top"
    else:
        title = _short(p, 90)
    return dict(kind=kind, title=title, why=reason.strip(),
                apply=kind in ("skills", "wording", "numbers"),
                priority={"essential": "Do first", "preferred": "Recommended"}.get(s.get("priority"), "Nice to have"))
