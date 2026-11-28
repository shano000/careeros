"""Structured document, render parity, and export-target tests."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))

import pytest

from app import document, export, pipeline

SAMPLES = pathlib.Path(__file__).parent.parent / "samples"
RESUME = (SAMPLES / "resume_sample.txt").read_text()
JD = (SAMPLES / "jd_sample.txt").read_text()


@pytest.fixture(scope="module")
def result():
    return pipeline.analyze_text(RESUME, JD)


def test_build_doc_captures_all_sections(result):
    doc = document.build_doc(result.resume, result.job, [], layout="technical")
    assert doc.name == "Dana Rivera"
    assert doc.email == "dana.rivera@example.com"
    assert len(doc.experience) == 2
    assert doc.experience[0].bullets
    assert doc.education and doc.certifications and doc.skills
    assert doc.summary


def test_render_parity_text_matches_lines(result):
    doc = document.build_doc(result.resume, result.job, [])
    lines = document.render_lines(doc)
    text = document.to_text(lines)
    # every experience bullet and skill present in text
    for e in doc.experience:
        for b in e.bullets:
            assert b in text
    for sk in doc.skills:
        assert sk in text


def test_layout_order_in_render(result):
    for layout, first_after_summary in (
            ("chronological", "EXPERIENCE"),
            ("technical", "TECHNICAL SKILLS"),
            ("hybrid", "SKILLS")):
        doc = document.build_doc(result.resume, result.job, [], layout=layout)
        text = document.to_text(document.render_lines(doc))
        assert first_after_summary in text
    tech = document.to_text(document.render_lines(
        document.build_doc(result.resume, result.job, [], layout="technical")))
    assert tech.index("TECHNICAL SKILLS") < tech.index("EXPERIENCE")
    assert tech.index("CERTIFICATIONS") < tech.index("EXPERIENCE")


def test_html_preview_escapes_and_structures(result):
    doc = document.build_doc(result.resume, result.job, [])
    html = document.to_html(document.render_lines(doc), doc.template)
    assert "Dana Rivera" in html
    assert "font-weight:700" in html          # name styled
    assert "EXPERIENCE" in html


def test_pdf_and_docx_generate(result):
    doc = document.build_doc(result.resume, result.job, [], template="classic")
    lines = document.render_lines(doc)
    pdf = document.to_pdf(lines, "classic")
    docx = export.to_docx(lines, "classic")
    assert pdf[:4] == b"%PDF"
    assert docx[:2] == b"PK"
    assert len(pdf) > 1000 and len(docx) > 1000


def test_all_templates_render(result):
    lines = document.render_lines(
        document.build_doc(result.resume, result.job, []))
    for tpl in ("modern", "classic", "compact"):
        assert document.to_pdf(lines, tpl)[:4] == b"%PDF"
        assert export.to_docx(lines, tpl)[:2] == b"PK"
        assert document.to_html(lines, tpl).startswith("<div")


def test_edited_doc_reflected_in_all_targets(result):
    doc = document.build_doc(result.resume, result.job, [])
    doc.name = "EDITED NAME"
    doc.skills.append("Rust")
    doc.experience[0].bullets.insert(0, "Fresh custom bullet")
    lines = document.render_lines(doc)
    text = document.to_text(lines)
    assert "EDITED NAME" in text
    assert "Rust" in text
    assert "Fresh custom bullet" in text
    assert document.to_pdf(lines)[:4] == b"%PDF"     # smoke: builds fine


def test_location_slot_split_and_rendered(result):
    from app.document import _split_location, DocExperience, ResumeDoc, \
        render_lines, to_text
    clean, loc = _split_location("Acme Corp, San Francisco, CA", "")
    assert loc == "San Francisco, CA"
    assert clean == "Acme Corp"
    clean, loc = _split_location("Globex", "Globex — Remote (US)  2020-2022")
    assert loc.startswith("Remote")
    # rendered into the role line
    doc = ResumeDoc(name="X", experience=[DocExperience(
        title="Engineer", company="Acme", location="Austin, TX",
        start="2021-01", end="", bullets=["Did work"])])
    txt = to_text(render_lines(doc))
    assert "Austin, TX" in txt
    assert "Engineer — Acme, Austin, TX" in txt


def test_custom_section_renders():
    from app.document import ResumeDoc, DocSection, render_lines, to_text
    doc = ResumeDoc(name="X", extras=[DocSection(
        key="custom_1", heading="LEADERSHIP & EXTRACURRICULARS",
        items=["President, Robotics Club", "Team captain, varsity soccer"])])
    txt = to_text(render_lines(doc))
    assert "LEADERSHIP & EXTRACURRICULARS" in txt
    assert "President, Robotics Club" in txt
    assert "- Team captain, varsity soccer" in txt


def test_extras_preserved_in_doc():
    extended = RESUME + (
        "\nProjects\n- Open-source Flask extension\n"
        "\nLanguages\nEnglish (native), Spanish\n")
    res = pipeline.analyze_text(extended, JD)
    doc = document.build_doc(res.resume, res.job, [])
    keys = {s.key for s in doc.extras}
    assert "projects" in keys and "languages" in keys
    text = document.to_text(document.render_lines(doc))
    assert "PROJECTS" in text and "Open-source Flask extension" in text
    assert "LANGUAGES" in text and "Spanish" in text
