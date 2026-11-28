"""DOCX export with three professional, ATS-safe templates.

All templates are single-column, no text boxes, no tables, no images, real
text headings — the properties parsers rely on. They differ only in
typography and spacing. Plain-text and PDF live in `document.py`; this module
owns the template registry (shared by all targets) and the DOCX writer.
"""
from __future__ import annotations

import io

# Top 3 document templates. `_web_font` / `_pdf_font*` map the design font to
# safe web and PDF equivalents so preview, DOCX, and PDF look consistent.
TEMPLATES: dict[str, dict] = {
    "modern": {
        "label": "Modern Clean",
        "description": ("Calibri, left-aligned, subtle navy accent headings "
                        "with a rule line. The contemporary default for most "
                        "corporate and tech applications."),
        "body_font": "Calibri", "body_size": 10.5,
        "name_size": 17, "heading_size": 11.5,
        "heading_color": (0x1F, 0x4E, 0x79),
        "heading_border": True, "center_header": False, "margins_in": 0.75,
        "_web_font": "'Segoe UI', Calibri, system-ui, sans-serif",
        "_pdf_font": "Helvetica", "_pdf_font_bold": "Helvetica-Bold",
    },
    "classic": {
        "label": "Classic Professional",
        "description": ("Cambria serif, centered name, understated uppercase "
                        "headings. Best for law, finance, government, "
                        "academia, and conservative industries."),
        "body_font": "Cambria", "body_size": 11,
        "name_size": 16, "heading_size": 12,
        "heading_color": (0x00, 0x00, 0x00),
        "heading_border": True, "center_header": True, "margins_in": 0.9,
        "_web_font": "Cambria, Georgia, 'Times New Roman', serif",
        "_pdf_font": "Times-Roman", "_pdf_font_bold": "Times-Bold",
    },
    "compact": {
        "label": "Compact One-Page",
        "description": ("Arial, tighter line spacing to fit dense "
                        "experience on one page (margins stay 0.75 in). Best for senior candidates "
                        "with long histories or strict 1-page requirements."),
        "body_font": "Arial", "body_size": 10,
        "name_size": 14, "heading_size": 10.5,
        "heading_color": (0x33, 0x33, 0x33),
        "heading_border": False, "center_header": False, "margins_in": 0.75,
        "_web_font": "Arial, Helvetica, system-ui, sans-serif",
        "_pdf_font": "Helvetica", "_pdf_font_bold": "Helvetica-Bold",
    },
}


def to_txt(text: str) -> bytes:
    return text.encode("utf-8")


def _add_bottom_border(paragraph):
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    pPr = paragraph._p.get_or_add_pPr()
    pBdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "6")
    bottom.set(qn("w:space"), "2")
    bottom.set(qn("w:color"), "999999")
    pBdr.append(bottom)
    pPr.append(pBdr)


def to_docx(lines: list[tuple[str, str]], template: str = "modern") -> bytes:
    """Render kind-tagged lines (from document.render_lines) to DOCX."""
    import docx
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches, Pt, RGBColor

    t = TEMPLATES.get(template, TEMPLATES["modern"])
    doc = docx.Document()
    for section in doc.sections:
        section.top_margin = Inches(t["margins_in"])
        section.bottom_margin = Inches(t["margins_in"])
        section.left_margin = Inches(t["margins_in"])
        section.right_margin = Inches(t["margins_in"])
    style = doc.styles["Normal"]
    style.font.name = t["body_font"]
    style.font.size = Pt(t["body_size"])
    style.paragraph_format.space_after = Pt(2 if template == "compact" else 4)
    heading_rgb = RGBColor(*t["heading_color"])
    compact = template == "compact"

    for kind, text in lines:
        if kind == "name":
            p = doc.add_paragraph()
            if t["center_header"]:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = p.add_run(text)
            run.bold = True
            run.font.size = Pt(t["name_size"])
        elif kind == "contact":
            p = doc.add_paragraph()
            if t["center_header"]:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = p.add_run(text)
            run.font.size = Pt(max(10, t["body_size"] - 0.5))
        elif kind == "heading":
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(6 if compact else 10)
            run = p.add_run(text)
            run.bold = True
            run.font.size = Pt(t["heading_size"])
            run.font.color.rgb = heading_rgb
            if t["heading_border"]:
                _add_bottom_border(p)
        elif kind == "role":
            p = doc.add_paragraph()
            run = p.add_run(text)
            run.bold = True
        elif kind == "bullet":
            doc.add_paragraph(text, style="List Bullet")
        else:  # plain
            doc.add_paragraph(text)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
