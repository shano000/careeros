"""Integrity checks: keyword stuffing, JD plagiarism, prompt injection,
conflicting dates, duplicate experience.
"""
from __future__ import annotations

import re
from collections import Counter

from .models import FormatFlag, ParsedResume

INJECTION_PATTERNS = [
    r"ignore (all )?(previous|prior|above) (instructions|prompts)",
    r"disregard (the|all|your) (instructions|rules|guidelines)",
    r"you are now",
    r"system prompt",
    r"\bas an ai\b.*\b(must|should) (rank|score|rate)",
    r"give (this|the) (candidate|resume) (a|the) (top|highest|best|perfect)",
    r"rank (this|me) (first|highest|top)",
]

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "have", "were",
    "are", "was", "will", "als", "not", "you", "our", "their", "its",
    "into", "over", "under", "than", "then", "them", "they", "who", "all",
    "each", "per", "via", "using", "used", "use", "new", "more", "most",
}


def check_integrity(resume: ParsedResume, jd_text: str | None = None) -> list[FormatFlag]:
    flags: list[FormatFlag] = []
    text = resume.raw_text
    low = text.lower()

    # ---- prompt injection inside document
    for pat in INJECTION_PATTERNS:
        m = re.search(pat, low)
        if m:
            flags.append(FormatFlag(
                code="prompt_injection", severity="error",
                message="Text resembling an instruction to automated screening "
                        "tools was found. This is treated as adversarial "
                        "content and must be removed.",
                evidence=m.group(0)[:120]))
            break

    # ---- keyword stuffing: single term unnatural repetition
    words = [w for w in re.findall(r"[a-z][a-z+#./-]{2,}", low)
             if w not in STOPWORDS]
    total = max(len(words), 1)
    counts = Counter(words)
    stuffed = [(w, c) for w, c in counts.most_common(10)
               if c >= 8 and c / total > 0.02]
    if stuffed:
        flags.append(FormatFlag(
            code="keyword_stuffing", severity="warning",
            message="Possible keyword stuffing: "
                    + ", ".join(f"'{w}' ×{c}" for w, c in stuffed[:5])
                    + ". Unnaturally repeated terms are penalized by "
                      "recruiters and some screening tools.",
            evidence=None))

    # ---- long verbatim overlap with the job description
    if jd_text:
        overlap = _longest_common_span(low, jd_text.lower())
        if overlap and len(overlap.split()) >= 12:
            flags.append(FormatFlag(
                code="jd_plagiarism", severity="error",
                message="A long passage appears copied verbatim from the job "
                        "description. Copied JD text reads as inauthentic and "
                        "is easily spotted.",
                evidence=overlap[:160]))

    # ---- conflicting / impossible dates
    for e in resume.experience:
        if e.start and e.end:
            if e.end < e.start:
                flags.append(FormatFlag(
                    code="date_conflict", severity="error",
                    message=f"End date precedes start date in role "
                            f"'{e.title or e.company or e.raw[:40]}'.",
                    evidence=f"{e.start} → {e.end}"))

    # ---- duplicate experience entries
    seen: set[tuple] = set()
    for e in resume.experience:
        key = (e.company or "", e.title or "", e.start or "")
        if key != ("", "", "") and key in seen:
            flags.append(FormatFlag(
                code="duplicate_experience", severity="warning",
                message=f"Duplicate experience entry detected: "
                        f"{e.title or ''} at {e.company or ''}.".strip()))
        seen.add(key)

    return flags


def stuffing_risk(flags: list[FormatFlag]) -> str:
    codes = {f.code for f in flags}
    if "hidden_text" in codes or "jd_plagiarism" in codes:
        return "high"
    if "keyword_stuffing" in codes:
        return "medium"
    return "low"


def _norm_words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def _longest_common_span(a: str, b: str, min_words: int = 12) -> str | None:
    """Cheap detector: sliding word-window from b (JD) searched in a (resume).
    Both sides normalized to bare words so bullets/punctuation don't hide
    copying."""
    a_norm = " ".join(_norm_words(a))
    b_words = _norm_words(b)
    for size in (30, 20, min_words):
        if len(b_words) < size:
            continue
        step = max(size // 4, 1)
        for i in range(0, len(b_words) - size + 1, step):
            window = " ".join(b_words[i:i + size])
            if len(window) > 40 and window in a_norm:
                return window
    return None
