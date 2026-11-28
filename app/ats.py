"""ATS compatibility simulator.

Configurable profiles approximating COMMON, PUBLICLY OBSERVABLE parsing
behaviors (strictness about headers/footers, tables, columns, file types).
No vendor's proprietary ranking algorithm is reproduced or claimed.
"""
from __future__ import annotations

from .models import ParsedResume

# profile: name -> sensitivity weights per issue code (penalty multiplier 0..2)
# Derived from widely documented parsing traits (e.g. header/footer loss,
# table linearization). These are approximations, clearly labeled as such.
PROFILES: dict[str, dict] = {
    "Workday":          {"header_footer": 2.0, "tables": 1.5, "columns": 1.5,
                         "images": 1.0, "exotic_bullets": 1.0,
                         "strict_sections": True},
    "Greenhouse":       {"header_footer": 1.0, "tables": 1.0, "columns": 1.0,
                         "images": 0.5, "exotic_bullets": 0.5,
                         "strict_sections": False},
    "Lever":            {"header_footer": 1.0, "tables": 1.0, "columns": 1.0,
                         "images": 0.5, "exotic_bullets": 0.5,
                         "strict_sections": False},
    "iCIMS":            {"header_footer": 1.5, "tables": 1.5, "columns": 1.5,
                         "images": 1.0, "exotic_bullets": 1.0,
                         "strict_sections": True},
    "Oracle Taleo":     {"header_footer": 2.0, "tables": 2.0, "columns": 2.0,
                         "images": 1.5, "exotic_bullets": 1.5,
                         "strict_sections": True},
    "SAP SuccessFactors": {"header_footer": 1.5, "tables": 1.5, "columns": 1.5,
                           "images": 1.0, "exotic_bullets": 1.0,
                           "strict_sections": True},
    "SmartRecruiters":  {"header_footer": 1.0, "tables": 1.0, "columns": 1.0,
                         "images": 0.5, "exotic_bullets": 0.5,
                         "strict_sections": False},
    "Ashby":            {"header_footer": 0.5, "tables": 1.0, "columns": 1.0,
                         "images": 0.5, "exotic_bullets": 0.5,
                         "strict_sections": False},
    "ADP Recruiting":   {"header_footer": 1.5, "tables": 1.5, "columns": 1.5,
                         "images": 1.0, "exotic_bullets": 1.0,
                         "strict_sections": True},
    "UKG":              {"header_footer": 1.5, "tables": 1.5, "columns": 1.5,
                         "images": 1.0, "exotic_bullets": 1.0,
                         "strict_sections": True},
    "BambooHR":         {"header_footer": 1.0, "tables": 1.0, "columns": 1.0,
                         "images": 0.5, "exotic_bullets": 0.5,
                         "strict_sections": False},
}

BASE_PENALTY = {"header_footer": 10, "tables": 8, "columns": 10, "images": 4,
                "exotic_bullets": 3, "emoji": 3, "hidden_text": 25,
                "no_text_layer": 60, "file_size": 5, "pdf_error": 60,
                "docx_error": 60}

DISCLAIMER = ("Profiles approximate commonly observed parsing behaviors; they "
              "do not reproduce any vendor's proprietary algorithm and are "
              "not a guarantee of any outcome.")


def simulate(resume: ParsedResume) -> list[dict]:
    reports = []
    flag_codes = [f.code for f in resume.format_flags]
    for name, profile in PROFILES.items():
        penalty = 0.0
        issues = []
        for code in flag_codes:
            base = BASE_PENALTY.get(code, 0)
            mult = profile.get(code, 1.0)
            p = base * mult
            if p:
                penalty += p
                issues.append({"code": code, "penalty": round(p, 1)})
        # field-level checks
        missing = []
        if not resume.contact.email:
            missing.append("email")
            penalty += 15
        if not resume.contact.phone:
            missing.append("phone")
            penalty += 5
        if not resume.contact.name:
            missing.append("name")
            penalty += 10
        if not resume.experience:
            missing.append("employment history")
            penalty += 25
        undated = sum(1 for e in resume.experience if not e.start)
        if undated:
            issues.append({"code": "undated_roles",
                           "penalty": round(undated * 4, 1)})
            penalty += undated * 4
        if profile.get("strict_sections"):
            have = {s.name for s in resume.sections}
            for req_sec in ("experience", "education"):
                if req_sec not in have:
                    missing.append(f"{req_sec} section")
                    penalty += 8
        score = max(0, round(100 - penalty))
        reports.append({
            "profile": name,
            "score": score,
            "issues": issues,
            "missing_fields": missing,
            "disclaimer": DISCLAIMER,
        })
    cross = round(sum(r["score"] for r in reports) / len(reports))
    reports.append({"profile": "Cross-ATS average", "score": cross,
                    "issues": [], "missing_fields": [],
                    "disclaimer": DISCLAIMER})
    return reports
