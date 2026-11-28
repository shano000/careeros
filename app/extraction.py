"""Document text extraction with format-risk detection.

Supports PDF, DOCX, TXT/MD/RTF-as-text, and pasted text. Produces the raw
text, an ATS reading-order preview, and format flags (tables, columns,
headers/footers, images, hidden text) that commonly break ATS parsers.
"""
from __future__ import annotations

import io
import re

from .models import FormatFlag


class ExtractionResult:
    def __init__(self, text: str, flags: list[FormatFlag], file_type: str):
        self.text = text
        self.flags = flags
        self.file_type = file_type


def extract(data: bytes, filename: str) -> ExtractionResult:
    name = (filename or "").lower()
    if name.endswith(".pdf") or data[:5] == b"%PDF-":
        return _extract_pdf(data)
    if name.endswith(".docx") or data[:2] == b"PK":
        return _extract_docx(data)
    # plain text family
    text = data.decode("utf-8", errors="replace")
    return ExtractionResult(text, _text_flags(text), "txt")


# ---------------------------------------------------------------- pdf

def _extract_pdf(data: bytes) -> ExtractionResult:
    import pdfplumber

    flags: list[FormatFlag] = []
    pages_text: list[str] = []
    hidden_text_found = False
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if len(data) > 2 * 1024 * 1024:
                flags.append(FormatFlag(
                    code="file_size", severity="warning",
                    message="File exceeds 2 MB; some ATS reject large files."))
            for i, page in enumerate(pdf.pages):
                text = page.extract_text() or ""
                pages_text.append(text)
                # images / graphics
                if page.images:
                    flags.append(FormatFlag(
                        code="images", severity="warning",
                        message=f"Page {i+1} contains {len(page.images)} image(s); "
                                "ATS parsers ignore images and any text inside them."))
                # tables
                tables = page.find_tables()
                if tables:
                    flags.append(FormatFlag(
                        code="tables", severity="warning",
                        message=f"Page {i+1} contains {len(tables)} table(s); table cells "
                                "may be read out of order by ATS parsers."))
                # multi-column heuristic: many words on the same line at
                # widely separated x positions
                if _looks_multicolumn(page):
                    flags.append(FormatFlag(
                        code="columns", severity="warning",
                        message=f"Page {i+1} appears to use a multi-column layout; "
                                "reading order may be scrambled by ATS parsers."))
                # hidden / white text
                for ch in page.chars[:5000]:
                    color = ch.get("non_stroking_color")
                    if color in ((1, 1, 1), (1.0, 1.0, 1.0), 1, 1.0):
                        hidden_text_found = True
                        break
            if not any(t.strip() for t in pages_text):
                flags.append(FormatFlag(
                    code="no_text_layer", severity="error",
                    message="No extractable text layer (scanned document?). "
                            "OCR would be required; many ATS will parse nothing."))
    except Exception as e:  # unreadable pdf
        flags.append(FormatFlag(code="pdf_error", severity="error",
                                message=f"PDF could not be parsed: {e}"))
    if hidden_text_found:
        flags.append(FormatFlag(
            code="hidden_text", severity="error",
            message="White/invisible text detected. Hidden keyword stuffing is "
                    "flagged by ATS and recruiters and must be removed."))
    text = "\n\n".join(pages_text)
    flags.extend(_text_flags(text))
    return ExtractionResult(text, flags, "pdf")


def _looks_multicolumn(page) -> bool:
    words = page.extract_words()
    if len(words) < 30:
        return False
    mid = page.width / 2
    lines: dict[int, list[float]] = {}
    for w in words:
        key = int(w["top"] // 5)
        lines.setdefault(key, []).append(w["x0"])
    both_sides = sum(
        1 for xs in lines.values()
        if any(x < mid - 40 for x in xs) and any(x > mid + 40 for x in xs)
    )
    return both_sides > len(lines) * 0.5 and both_sides > 8


# ---------------------------------------------------------------- docx

def _extract_docx(data: bytes) -> ExtractionResult:
    import docx

    flags: list[FormatFlag] = []
    try:
        doc = docx.Document(io.BytesIO(data))
    except Exception as e:
        return ExtractionResult("", [FormatFlag(
            code="docx_error", severity="error",
            message=f"DOCX could not be parsed: {e}")], "docx")

    parts: list[str] = []
    hidden = False
    for p in doc.paragraphs:
        if p.text.strip():
            parts.append(p.text)
        for run in p.runs:
            f = run.font
            if f.hidden or (f.color and f.color.rgb is not None
                            and str(f.color.rgb) == "FFFFFF"):
                if run.text.strip():
                    hidden = True
    if doc.tables:
        flags.append(FormatFlag(
            code="tables", severity="warning",
            message=f"Document contains {len(doc.tables)} table(s); cells may be "
                    "read out of order by ATS parsers."))
        for t in doc.tables:
            for row in t.rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    parts.append(" | ".join(dict.fromkeys(cells)))
    # headers/footers
    for section in doc.sections:
        hdr = "\n".join(p.text for p in section.header.paragraphs if p.text.strip())
        ftr = "\n".join(p.text for p in section.footer.paragraphs if p.text.strip())
        if hdr or ftr:
            content = (hdr + " " + ftr).strip()
            sev = "error" if _looks_like_contact(content) else "warning"
            flags.append(FormatFlag(
                code="header_footer", severity=sev,
                message="Content found in header/footer" +
                        (" including contact info, which many ATS discard."
                         if sev == "error" else
                         "; many ATS ignore headers and footers."),
                evidence=content[:120]))
            parts.insert(0, content)
    if hidden:
        flags.append(FormatFlag(
            code="hidden_text", severity="error",
            message="Hidden or white text detected. Hidden keyword stuffing is "
                    "flagged by ATS and recruiters and must be removed."))
    text = "\n".join(parts)
    flags.extend(_text_flags(text))
    return ExtractionResult(text, flags, "docx")


# ---------------------------------------------------------------- shared

_CONTACT_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}")


def _looks_like_contact(text: str) -> bool:
    return bool(_CONTACT_RE.search(text))


def _text_flags(text: str) -> list[FormatFlag]:
    flags: list[FormatFlag] = []
    # unusual bullet characters
    exotic = set(re.findall(r"[✦✪➤❖◆▶️🔹🞄]", text))
    if exotic:
        flags.append(FormatFlag(
            code="exotic_bullets", severity="warning",
            message=f"Non-standard bullet characters {''.join(exotic)} may render "
                    "as garbage in some parsers. Use -, •, or *."))
    # emoji / icons
    if re.search(r"[\U0001F300-\U0001FAFF]", text):
        flags.append(FormatFlag(
            code="emoji", severity="warning",
            message="Emoji/icons detected; ATS parsers may corrupt surrounding text."))
    # very long lines suggest table flattening
    return flags
