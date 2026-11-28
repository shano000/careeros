"""Qualification-gap analysis: disqualifying / addressable / transferable /
genuine, with ethical next steps. Never conceals a mandatory gap.
"""
from __future__ import annotations

from .matching import transferable_candidates
from .models import (Gap, GapType, KeywordCategory, MatchEvidence, ParsedResume,
                     RequirementLevel, RequirementMatch)

HIGH_RISK_CATEGORIES = {KeywordCategory.REGULATORY, KeywordCategory.EDUCATION,
                        KeywordCategory.CERTIFICATION}

ETHICAL_STEPS = {
    KeywordCategory.HARD_SKILL: (
        "Consider a targeted course, a portfolio project, or open-source "
        "contribution demonstrating this skill; or address the gap honestly "
        "in your cover letter."),
    KeywordCategory.TOOL: (
        "Hands-on practice via free tiers/sandboxes plus a small demo project "
        "is often enough to defensibly list familiarity."),
    KeywordCategory.CERTIFICATION: (
        "Schedule the certification exam, or state 'in progress' only if you "
        "are actually enrolled."),
    KeywordCategory.EDUCATION: (
        "Do not claim the degree. Some employers accept equivalent "
        "experience — address this directly in the cover letter, or target "
        "roles matching your education."),
    KeywordCategory.REGULATORY: (
        "Clearances and work authorization cannot be finessed. Apply only if "
        "you meet or can obtain the requirement."),
}
DEFAULT_STEP = ("Consider training, volunteering, or targeting a role that "
                "better matches your current experience; address the gap "
                "honestly in a cover letter.")


def analyze_gaps(resume: ParsedResume,
                 matches: list[RequirementMatch]) -> list[Gap]:
    gaps: list[Gap] = []
    for m in matches:
        if m.matched:
            # matched, but weakly presented -> addressable
            if m.confidence < 0.95 or not any(
                    e.section == "experience" for e in m.evidence):
                gaps.append(Gap(
                    requirement=m.requirement, gap_type=GapType.ADDRESSABLE,
                    explanation=(f"'{m.requirement.skill or m.requirement.text[:40]}' "
                                 "is present but weakly presented: "
                                 + ("only outside the experience section. "
                                    if not any(e.section == "experience"
                                               for e in m.evidence)
                                    else "matched via non-exact terminology. ")
                                 + "Recruiters and keyword search may miss it."),
                    recommended_action=("Use the job posting's exact term and "
                                        "connect it to a work achievement "
                                        "bullet."),
                    adjacent_evidence=m.evidence))
            continue

        # unmatched
        transf = transferable_candidates(resume, m.requirement)
        if transf:
            adj_ev = [MatchEvidence(text=e["text"], section=e["section"],
                                    line=e["line"])
                      for t in transf for e in t["evidence"]][:4]
            gaps.append(Gap(
                requirement=m.requirement, gap_type=GapType.TRANSFERABLE,
                explanation=(f"No direct evidence of "
                             f"'{m.requirement.skill}', but adjacent "
                             f"experience exists: "
                             + ", ".join(t["skill"] for t in transf) + "."),
                recommended_action=(
                    "Present the adjacent skill truthfully (e.g. 'cloud "
                    "platforms: AWS, learning " + str(m.requirement.skill) +
                    "' only if true). Never claim the exact skill without "
                    "experience."),
                adjacent_evidence=adj_ev))
        elif (m.requirement.level == RequirementLevel.MANDATORY
              and (m.requirement.category in HIGH_RISK_CATEGORIES
                   or m.requirement.importance >= 0.6)):
            gaps.append(Gap(
                requirement=m.requirement, gap_type=GapType.DISQUALIFYING,
                explanation=(f"Mandatory requirement "
                             f"'{m.requirement.skill or m.requirement.text[:50]}' "
                             "has no supporting evidence in your history. "
                             "This may screen you out."),
                recommended_action=ETHICAL_STEPS.get(
                    m.requirement.category, DEFAULT_STEP)
                + " This gap will not be hidden or papered over."))
        else:
            gaps.append(Gap(
                requirement=m.requirement, gap_type=GapType.GENUINE,
                explanation=(f"'{m.requirement.skill or m.requirement.text[:50]}' "
                             f"({m.requirement.level.value}) is not evidenced "
                             "in your career history."),
                recommended_action=ETHICAL_STEPS.get(
                    m.requirement.category, DEFAULT_STEP)))
    return gaps
