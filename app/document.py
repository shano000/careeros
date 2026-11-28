"""Structured, fully-editable resume document.

`ResumeDoc` is the single source of truth for the final resume. It is built
from the parsed resume + approved suggestions, then handed to the frontend as
editable sections. Every render target (plain text, HTML page preview, DOCX,
PDF) is produced from ONE canonical `render_lines()` pass, so the on-screen
preview and the downloaded file are guaranteed to match.
"""
from __future__ import annotations

import html
import io
import re

from pydantic import BaseModel, Field

from . import taxonomy
from .models import ParsedResume, ParsedJob, Suggestion

_BULLET = re.compile(r"^\s*[-•*▪◦‣·]\s*")


# ------------------------------------------------------------------ model

class DocExperience(BaseModel):
    title: str = ""
    company: str = ""
    location: str = ""         # city, state / remote
    start: str = ""
    end: str = ""              # "" => Present
    bullets: list[str] = Field(default_factory=list)


class DocSection(BaseModel):
    """A generic list-of-lines section (education, certs, projects, …)."""
    key: str
    heading: str
    items: list[str] = Field(default_factory=list)
    kind: str = "bullet"      # bullet | plain


class ResumeDoc(BaseModel):
    name: str = ""
    headline: str = ""         # professional title shown under the name
    location: str = ""
    phone: str = ""
    email: str = ""
    linkedin: str = ""
    website: str = ""
    summary: str = ""
    skills: list[str] = Field(default_factory=list)
    experience: list[DocExperience] = Field(default_factory=list)
    education: list[str] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    extras: list[DocSection] = Field(default_factory=list)
    layout: str = "chronological"
    template: str = "modern"

    def contact_line(self) -> str:
        bits = [b for b in (self.location, self.phone, self.email,
                            self.linkedin, self.website) if b]
        return "  |  ".join(bits)


# ------------------------------------------------------------ build from parse

_EXTRA_HEADINGS = {"projects": "PROJECTS", "awards": "AWARDS & HONORS",
                   "volunteer": "VOLUNTEER EXPERIENCE",
                   "publications": "PUBLICATIONS", "languages": "LANGUAGES"}


def _norm(t: str) -> str:
    return _BULLET.sub("", t or "").strip()


def build_doc(resume: ParsedResume, job: ParsedJob,
              approved: list[Suggestion], layout: str = "chronological",
              template: str = "modern") -> ResumeDoc:
    repl = {_norm(s.original): _norm(s.proposed) for s in approved
            if s.original and s.proposed and _norm(s.original) != _norm(s.proposed)}
    added = [taxonomy.display_name(s.add_skill) for s in approved
             if s.add_skill and s.add_skill.lower()
             not in {x.lower() for x in resume.skills}]

    def fix(t: str) -> str:
        return repl.get(_norm(t), t)

    # summary section body
    summary_lines = _section_body(resume, "summary")
    exp = []
    for e in resume.experience:
        company, loc = _split_location(e.company or "", e.raw or "")
        exp.append(DocExperience(
            title=e.title or "", company=company, location=loc,
            start=e.start or "", end=e.end or "",
            bullets=[fix(b) for b in e.bullets]))

    extras = []
    for key, head in _EXTRA_HEADINGS.items():
        body = resume.extra_sections.get(key)
        if body:
            extras.append(DocSection(
                key=key, heading=head,
                items=[fix(x) for x in body],
                kind="plain" if key == "languages" else "bullet"))

    return ResumeDoc(
        name=resume.contact.name or "",
        location=resume.contact.location or "",
        phone=resume.contact.phone or "",
        email=resume.contact.email or "",
        linkedin=resume.contact.linkedin or "",
        summary="\n".join(fix(l) for l in summary_lines),
        skills=list(resume.skills) + added,
        experience=exp,
        education=[fix(ed.raw) for ed in resume.education],
        certifications=[fix(c) for c in resume.certifications],
        extras=extras, layout=layout, template=template)


# "City, ST" (2-letter state) or "Remote" / "Remote (US)"
_REMOTE_RE = re.compile(r"\bRemote(?:\s*\([^)]+\))?", re.I)
_CITY_STATE_RE = re.compile(
    r"\b([A-Z][A-Za-z.\-]+(?:\s+[A-Z][A-Za-z.\-]+)*,\s*(?:[A-Z]{2}\b|(?:The\s+)?(?:Bahamas|Jamaica|Barbados|Trinidad and Tobago|Canada|Mexico|"
    r"United Kingdom|UK|Ireland|India|Nigeria|Ghana|Kenya|South Africa|Germany|France|Spain|Netherlands|Australia|Singapore|Philippines|Brazil)\b))")


def _split_location(company: str, raw: str) -> tuple[str, str]:
    """Pull a city/state (or Remote) out of the company or raw header, so it
    lands in its own slot. Returns (clean_company, location)."""
    for src in (company, raw):
        cs = _CITY_STATE_RE.search(src)
        if cs:
            loc = cs.group(1).strip()
            clean = company.replace(loc, "").strip(" ,-|") if loc in company \
                else company
            return clean or company, loc
        rm = _REMOTE_RE.search(src)
        if rm:
            loc = rm.group(0).strip()
            clean = company.replace(loc, "").strip(" ,-|") if loc in company \
                else company
            return clean or company, loc
    return company, ""


def _section_body(resume: ParsedResume, name: str) -> list[str]:
    for s in resume.sections:
        if s.name == name:
            lines = resume.raw_text.splitlines()[s.start_line + 1:s.end_line + 1]
            return [l.strip() for l in lines if l.strip()]
    return []


# ------------------------------------------------------------ canonical render

# each rendered element is (kind, text); kind drives styling in every target
# kinds: name | contact | heading | role | bullet | plain

LAYOUT_ORDER = {
    "chronological": ["summary", "experience", "skills", "education",
                      "certifications"],
    "hybrid": ["summary", "skills", "experience", "certifications",
               "education"],
    "technical": ["summary", "skills", "certifications", "experience",
                  "education"],
}


_MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep",
        "Oct", "Nov", "Dec"]


def human_date(d: str) -> str:
    """'2023-12' -> 'Dec 2023'. Recruiters and ATS parsers read month-year
    reliably; bare ISO year-month is often misread. Other text passes through."""
    m = re.fullmatch(r"\s*((?:19|20)\d{2})-(\d{1,2})\s*", d or "")
    if m and 1 <= int(m.group(2)) <= 12:
        return f"{_MON[int(m.group(2)) - 1]} {m.group(1)}"
    return (d or "").strip()


def render_lines(doc: ResumeDoc) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    if doc.name:
        out.append(("name", doc.name))
    if doc.headline.strip():
        out.append(("contact", doc.headline.strip()))
    cl = doc.contact_line()
    if cl:
        out.append(("contact", cl))

    def block(key: str) -> list[tuple[str, str]]:
        b: list[tuple[str, str]] = []
        if key == "summary" and doc.summary.strip():
            b.append(("heading", "PROFESSIONAL SUMMARY"))
            for ln in doc.summary.splitlines():
                if ln.strip():
                    b.append(("plain", ln.strip()))
        elif key == "skills" and doc.skills:
            head = "TECHNICAL SKILLS" if doc.layout == "technical" else "SKILLS"
            b.append(("heading", head))
            b.append(("plain", ", ".join(s for s in doc.skills if s.strip())))
        elif key == "experience" and doc.experience:
            b.append(("heading", "EXPERIENCE"))
            for e in doc.experience:
                hdr = " — ".join(x for x in (e.title, e.company) if x)
                if e.location:
                    hdr = (hdr + ", " + e.location) if hdr else e.location
                dates = f"  ({human_date(e.start)} – {human_date(e.end) or 'Present'})" if e.start else ""
                b.append(("role", (hdr or "").strip() + dates))
                for bl in e.bullets:
                    if bl.strip():
                        b.append(("bullet", bl.strip()))
        elif key == "education" and doc.education:
            b.append(("heading", "EDUCATION"))
            for ln in doc.education:
                if ln.strip():
                    b.append(("plain", ln.strip()))
        elif key == "certifications" and doc.certifications:
            b.append(("heading", "CERTIFICATIONS"))
            for c in doc.certifications:
                if c.strip():
                    b.append(("bullet", c.strip()))
        return b

    for key in LAYOUT_ORDER.get(doc.layout, LAYOUT_ORDER["chronological"]):
        out += block(key)
    for sec in doc.extras:
        items = [i for i in sec.items if i.strip()]
        if items:
            out.append(("heading", sec.heading))
            for it in items:
                out.append((sec.kind, it.strip()))
    return out


def lines_from_text(text: str) -> list[tuple[str, str]]:
    """Classify free-typed text (final_text path) into kinds."""
    out = []
    lines = [l for l in text.splitlines()]
    seen_content = False
    for i, raw in enumerate(lines):
        t = raw.strip()
        if not t:
            continue
        if not seen_content:
            out.append(("name", t))
            seen_content = True
            continue
        if len(out) == 1 and "|" in t:
            out.append(("contact", t))
        elif t.isupper() and len(t) < 34:
            out.append(("heading", t))
        elif _BULLET.match(raw):
            out.append(("bullet", _norm(t)))
        elif "(" in t and re.search(r"\d{4}", t) and ("–" in t or "-" in t):
            out.append(("role", t))
        else:
            out.append(("plain", t))
    return out


# ------------------------------------------------------------ targets: text

def to_text(lines: list[tuple[str, str]]) -> str:
    out = []
    for kind, text in lines:
        out.append(f"- {text}" if kind == "bullet" else text)
    return "\n".join(out).strip() + "\n"


# ------------------------------------------------------------ targets: html

def to_html(lines: list[tuple[str, str]], template: str = "modern") -> str:
    """A page-like preview fragment (returns inner HTML of a .page element)."""
    from .export import TEMPLATES
    t = TEMPLATES.get(template, TEMPLATES["modern"])
    hc = "#%02x%02x%02x" % t["heading_color"]
    center = "text-align:center" if t["center_header"] else ""
    border = ("border-bottom:1px solid #c9c9c9;padding-bottom:2px"
              if t["heading_border"] else "")
    parts = [f'<div style="font-family:{t["_web_font"]};color:#1a1a1a">']
    for kind, text in lines:
        e = html.escape(text)
        if kind == "name":
            parts.append(f'<div style="font-size:22px;font-weight:700;'
                         f'letter-spacing:.5px;{center}">{e}</div>')
        elif kind == "contact":
            parts.append(f'<div style="font-size:12px;color:#555;margin:2px 0 '
                         f'10px;{center}">{e}</div>')
        elif kind == "heading":
            parts.append(f'<div style="font-size:13px;font-weight:700;'
                         f'text-transform:uppercase;letter-spacing:.6px;'
                         f'color:{hc};margin:14px 0 4px;{border}">{e}</div>')
        elif kind == "role":
            parts.append(f'<div style="font-size:13px;font-weight:600;'
                         f'margin-top:6px">{e}</div>')
        elif kind == "bullet":
            parts.append(f'<div style="font-size:12.5px;margin:2px 0 2px 16px;'
                         f'text-indent:-12px">• {e}</div>')
        else:  # plain
            parts.append(f'<div style="font-size:12.5px;margin:2px 0">{e}</div>')
    parts.append("</div>")
    return "".join(parts)


# ------------------------------------------------------------ targets: pdf

def to_pdf(lines: list[tuple[str, str]], template: str = "modern") -> bytes:
    from reportlab.lib.pagesizes import LETTER
    from reportlab.lib.units import inch
    from reportlab.lib.enums import TA_CENTER, TA_LEFT
    from reportlab.lib.colors import HexColor
    from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer,
                                    HRFlowable)
    from reportlab.lib.styles import ParagraphStyle
    from .export import TEMPLATES

    t = TEMPLATES.get(template, TEMPLATES["modern"])
    m = t["margins_in"] * inch
    buf = io.BytesIO()
    docp = SimpleDocTemplate(buf, pagesize=LETTER, topMargin=m, bottomMargin=m,
                             leftMargin=m, rightMargin=m)
    hc = HexColor("#%02x%02x%02x" % t["heading_color"])
    font = t["_pdf_font"]
    fb = t["_pdf_font_bold"]
    center = t["center_header"]
    styles = {
        "name": ParagraphStyle("name", fontName=fb, fontSize=t["name_size"],
                               alignment=TA_CENTER if center else TA_LEFT,
                               spaceAfter=2, leading=t["name_size"] + 2),
        "contact": ParagraphStyle("contact", fontName=font,
                                  fontSize=max(10, t["body_size"] - 0.5),
                                  textColor=HexColor("#555555"),
                                  alignment=TA_CENTER if center else TA_LEFT,
                                  spaceAfter=6),
        "heading": ParagraphStyle("heading", fontName=fb,
                                  fontSize=t["heading_size"], textColor=hc,
                                  spaceBefore=8, spaceAfter=3),
        "role": ParagraphStyle("role", fontName=fb, fontSize=t["body_size"],
                               spaceBefore=4, spaceAfter=1),
        "bullet": ParagraphStyle("bullet", fontName=font,
                                 fontSize=t["body_size"], leftIndent=12,
                                 bulletIndent=2, spaceAfter=1,
                                 leading=t["body_size"] + 3),
        "plain": ParagraphStyle("plain", fontName=font, fontSize=t["body_size"],
                                spaceAfter=1, leading=t["body_size"] + 3),
    }
    flow = []
    for kind, text in lines:
        safe = html.escape(text)
        if kind == "heading":
            flow.append(Paragraph(safe, styles["heading"]))
            if t["heading_border"]:
                flow.append(HRFlowable(width="100%", thickness=0.5,
                                       color=HexColor("#c9c9c9"),
                                       spaceBefore=1, spaceAfter=3))
        elif kind == "bullet":
            flow.append(Paragraph(safe, styles["bullet"], bulletText="•"))
        else:
            flow.append(Paragraph(safe, styles.get(kind, styles["plain"])))
    docp.build(flow)
    return buf.getvalue()
