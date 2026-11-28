"""Resume quality guidelines from published career guidance.

Each rule is a plain-language, checkable summary (not a quotation) of advice
that recurs across:
  - Harvard Mignone Center for Career Success ("Create a strong resume";
    GSAS master's resume guide)
  - LinkedIn guidance for job seekers on ATS-friendly resumes
  - Resume.io resume guides and ATS-friendly template guidance
Rules are checked against the document exactly as it is exported.
"""
from __future__ import annotations

import io
import re
from datetime import date

from . import document, export

HARVARD = "Harvard career services"
LINKEDIN = "LinkedIn"
RESUMEIO = "Resume.io"

SOURCES = {
    HARVARD: "https://careerservices.fas.harvard.edu/resources/create-a-strong-resume",
    LINKEDIN: "https://www.linkedin.com/top-content/career/resume-tips/how-to-write-an-ats-compliant-resume/",
    RESUMEIO: "https://resume.io/resume-templates/ats",
}

# Common resume action verbs (Harvard groups these by leadership, technical,
# research, communication, etc.). Past and present forms are both accepted.
VERBS = set("""
accelerate accomplish achieve adapt address administer advise advocate analyze apply architect arrange assemble assess assist audit
automate balance build calculate catalog chair champion clarify coach collaborate compile complete compose conduct configure consolidate
construct consult contribute convert coordinate create cultivate debug decrease define deliver deploy design develop devise diagnose direct
document draft drive edit educate eliminate enable engineer enhance establish evaluate execute expand expedite facilitate forecast formulate
found gather generate guide handle head identify implement improve increase influence inform initiate innovate inspect install instruct
integrate interpret interview introduce investigate launch lead led liaise maintain manage map market measure mentor migrate model moderate
modernize monitor motivate negotiate operate optimize orchestrate organize oversee partner perform pilot plan prepare present prioritize
process produce program promote propose prototype provide publish raise recommend reconcile record recruit redesign reduce refactor refine
remodel reorganize repair report represent research resolve restructure revamp review revise run scale schedule secure select serve set ship
simplify solve spearhead standardize streamline strengthen structure supervise support survey synthesize teach test train transform
translate troubleshoot tutor enter gather utilize unify update upgrade utilize validate verify write won mentored taught built ran wrote grew drove
""".split())

PRONOUNS = re.compile(r"\b(I|me|my|mine|we|our|us)\b")
WEAK = re.compile(r"^(responsible for|duties included|tasked with|worked on|helped( with)?|assisted with)\b", re.I)
PASSIVE = re.compile(r"\b(was|were|been|being)\s+\w+ed\b", re.I)
NUMBER = re.compile(r"\d|%|\$")
ABBREV = re.compile(r"\b(dept|mgmt|govt|approx|w/|w/o|etc|yrs?|info|admin)\b\.?", re.I)
LEAVE_OUT = re.compile(r"references (available|upon)|date of birth|\bage:\s*\d|\bgender\b|marital status|\bnationality\b|\bphoto\b", re.I)
STANDARD_HEADINGS = {"PROFESSIONAL SUMMARY", "SUMMARY", "SKILLS", "TECHNICAL SKILLS", "EXPERIENCE", "RELEVANT EXPERIENCE",
                     "EDUCATION", "CERTIFICATIONS", "SELECTED PROJECTS", "PROJECTS", "LEADERSHIP", "AWARDS", "VOLUNTEER EXPERIENCE"}


def _verb(bullet: str) -> bool:
    w = re.sub(r"[^a-z]", "", (bullet.split() or [""])[0].lower())
    if not w:
        return False
    stems = {w, w[:-1], w[:-2], w[:-3], w[:-2] + "e" if w.endswith("ed") else w, w[:-3] + "y" if w.endswith("ied") else w,
             w[:-1] if w.endswith("s") else w, w[:-3] + "e" if w.endswith("ing") else w, w[:-3] if w.endswith("ing") else w}
    return bool(stems & VERBS)


def pages(doc: document.ResumeDoc, template: str) -> int:
    pdf = document.to_pdf(document.render_lines(doc), template)
    return max(1, len(re.findall(rb"/Type\s*/Page[^s]", pdf)))


def _rule(id, label, sources, ok, detail="", fix="", where=None):
    return dict(id=id, label=label, sources=sources, ok=bool(ok), detail=detail, fix=fix if not ok else "", where=where or [])


def check(doc: document.ResumeDoc, template: str = "modern", today: date | None = None) -> list[dict]:
    today = today or date.today()
    t = export.TEMPLATES.get(template, export.TEMPLATES["modern"])
    lines = document.render_lines(doc)
    text = document.to_text(lines)
    bullets = [(r.title, b) for r in doc.experience for b in r.bullets if b.strip()]
    out = []

    # --- Contact & header -------------------------------------------------
    miss = [k for k, v in (("email", doc.email), ("phone", doc.phone), ("city and state", doc.location)) if not v.strip()]
    out.append(_rule("contact", "Name, email, phone and city on top", [HARVARD, RESUMEIO], not miss,
                     "All present" if not miss else "Missing: " + ", ".join(miss),
                     "Add your " + " and ".join(miss) + " under your name. Harvard lists missing contact details as a top-5 mistake."))
    has_li = "linkedin.com/in/" in (doc.linkedin + " " + doc.website).lower()
    out.append(_rule("linkedin", "LinkedIn profile link included", [LINKEDIN], has_li, "",
                     "Add your linkedin.com/in/… address to the contact line."))
    out.append(_rule("leaveout", "No photo, age, gender or references", [HARVARD], not LEAVE_OUT.search(text), "",
                     "Remove personal details and “References available upon request”. Employers ask for references later."))

    # --- Length & layout --------------------------------------------------
    n = pages(doc, template)
    out.append(_rule("length", "Fits on one page", [HARVARD, LINKEDIN], n == 1, f"{n} page{'s' if n > 1 else ''}",
                     "One page is the norm for bachelor's and master's candidates. Cut the oldest or least relevant bullets first."))
    out.append(_rule("margins", "Margins at least 0.75 inch", [HARVARD], t["margins_in"] >= 0.75, f"{t['margins_in']} in",
                     "Pick a template with wider margins, or shorten content instead of shrinking margins."))
    out.append(_rule("font", "Readable font, 10–12 pt", [HARVARD, LINKEDIN], 10 <= t["body_size"] <= 12, f"{t['body_size']} pt",
                     "Use 10–12 pt body text in a standard font such as Calibri, Arial or Cambria."))
    heads = [v for k, v in lines if k == "heading"]
    odd = [h for h in heads if h not in STANDARD_HEADINGS]
    out.append(_rule("headings", "Standard section headings, single column", [LINKEDIN, RESUMEIO], not odd,
                     "Summary, Skills, Experience, Education…" if not odd else "Unusual: " + ", ".join(odd),
                     "Rename sections to standard titles so hiring software files them correctly."))

    # --- Sections ---------------------------------------------------------
    words = len(doc.summary.split())
    out.append(_rule("summary", "Short summary at the top (2–4 lines)", [RESUMEIO, LINKEDIN], 15 <= words <= 75,
                     f"{words} words",
                     "Write 2–4 lines: who you are, your strongest skills for this job, and one standout result."
                     if words < 15 else "Trim the summary to 2–4 lines; move details into bullets."))
    out.append(_rule("skills", "Skills section uses the posting's terms", [LINKEDIN, RESUMEIO], 5 <= len(doc.skills) <= 20,
                     f"{len(doc.skills)} skills",
                     "List 5–20 skills you genuinely have, using the job posting's wording."))
    edu_ok = bool(doc.education) and all(re.search(r"(19|20)\d{2}", e) for e in doc.education)
    out.append(_rule("education", "Education lists degree, school and date", [HARVARD, RESUMEIO], edu_ok,
                     f"{len(doc.education)} entr{'y' if len(doc.education) == 1 else 'ies'}",
                     "Give each degree, the school and the graduation (or expected) date."))

    # --- Experience entries -----------------------------------------------
    no_loc = [r.title or r.company for r in doc.experience if not r.location.strip()]
    no_date = [r.title or r.company for r in doc.experience if not r.start.strip()]
    out.append(_rule("entries", "Each job shows title, employer, location and dates", [HARVARD, RESUMEIO],
                     not no_loc and not no_date and all(r.title and r.company for r in doc.experience),
                     "Complete" if not (no_loc or no_date) else
                     "; ".join(x for x in ("No location: " + ", ".join(no_loc) if no_loc else "",
                                            "No dates: " + ", ".join(no_date) if no_date else "") if x),
                     "Add the city and state (or country, or “Remote”) and start–end dates to each job.", no_loc + no_date))

    def order_key(r):
        return (r.end.strip() == "", r.end or "9999", r.start or "")
    ordered = sorted(doc.experience, key=order_key, reverse=True)
    out.append(_rule("order", "Most recent job first", [HARVARD, RESUMEIO],
                     [id(r) for r in ordered] == [id(r) for r in doc.experience], "",
                     "List jobs newest first (current roles at the top)."))
    cutoff = f"{today.year - 10}-{today.month:02d}"
    old = [r.title for r in doc.experience if r.end and r.end < cutoff]
    out.append(_rule("recent", "Focus on the last 10 years", [RESUMEIO], not old, "",
                     "Drop or shorten roles that ended over 10 years ago: " + ", ".join(old), old))
    heavy = [r.title for r in doc.experience if len(r.bullets) > 6]
    out.append(_rule("bulletcount", "2–5 bullets for main roles", [RESUMEIO],
                     not heavy and (not doc.experience or len(doc.experience[0].bullets) >= 2),
                     "", "Keep 2–5 of your strongest bullets per role; cut the rest.", heavy))

    # --- Bullets ----------------------------------------------------------
    weak = [b for _, b in bullets if not _verb(b) or WEAK.search(b)]
    out.append(_rule("verbs", "Bullets start with an action verb", [HARVARD, RESUMEIO], not weak,
                     f"{len(bullets) - len(weak)} of {len(bullets)}",
                     "Start each bullet with a verb like Built, Led, Analyzed or Improved, not “Responsible for”.", weak[:5]))
    pro = [b for _, b in bullets if PRONOUNS.search(b)]
    out.append(_rule("pronouns", "No “I”, “my” or “we”", [HARVARD], not pro, "",
                     "Drop personal pronouns and start with the action.", pro[:5]))
    pas = [b for _, b in bullets if PASSIVE.search(b)]
    out.append(_rule("active", "Active, not passive, language", [HARVARD], not pas, "",
                     "Rewrite “was responsible for / was selected to” as what you did.", pas[:5]))
    long = [b for _, b in bullets if len(b.split()) > 32]
    out.append(_rule("concise", "Bullets fit on 1–2 lines", [HARVARD, LINKEDIN], not long,
                     "", "Cut bullets to about 30 words: action, what, result.", long[:5]))
    quant = sum(bool(NUMBER.search(b)) for _, b in bullets)
    out.append(_rule("results", "Results are shown with numbers", [HARVARD, RESUMEIO, LINKEDIN], quant >= 2,
                     f"{quant} bullet{'s' if quant != 1 else ''} with a number",
                     "Where it's true, add how many, how much or how fast. Harvard lists not showing results as a top-5 mistake."))
    ab = sorted({m.group(0) for _, b in bullets for m in [ABBREV.search(b)] if m})
    out.append(_rule("abbrev", "No informal abbreviations", [HARVARD], not ab, "",
                     "Write words out in full: " + ", ".join(ab), ab))
    ends = {b.rstrip()[-1:] == "." for _, b in bullets}
    prose = " ".join([doc.summary] + [b for _, b in bullets])
    dbl = re.search(r"\S  +\S|\b(\w+) \1\b", prose, re.I)
    out.append(_rule("consistent", "Consistent punctuation, no typos like doubled words", [HARVARD], len(ends) <= 1 and not dbl,
                     "", "End every bullet the same way (all with a period or none) and proofread for repeated words."))
    return out


def summary(rules: list[dict]) -> dict:
    return dict(rules=rules, met=sum(r["ok"] for r in rules), total=len(rules), sources=SOURCES)
