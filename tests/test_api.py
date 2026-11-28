import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
SAMPLES = pathlib.Path(__file__).parent.parent / "samples"
RESUME = (SAMPLES / "resume_sample.txt").read_text()
JD = (SAMPLES / "jd_sample.txt").read_text()


def _analyze():
    r = client.post("/api/analyze/text",
                    json={"resume_text": RESUME, "jd_text": JD})
    assert r.status_code == 200
    return r.json()


def test_analyze_endpoint():
    d = _analyze()
    assert "session_id" in d
    assert d["score"]["total"] > 0
    assert d["ats_reports"]
    assert d["recommended_layout"] in d["layouts"]
    assert len(d["layouts"]) == 3


def test_layout_choice_in_build_and_export():
    d = _analyze()
    sid = d["session_id"]
    for layout, marker in (("technical", "TECHNICAL SKILLS"),
                           ("hybrid", "SKILLS"),
                           ("chronological", "EXPERIENCE")):
        r = client.post(f"/api/session/{sid}/resume",
                        json={"approved_indexes": [], "layout": layout})
        assert r.status_code == 200
        assert marker in r.json()["ats_resume"]
        assert r.json()["layout"] == layout
    r = client.post(f"/api/session/{sid}/resume",
                    json={"approved_indexes": [], "layout": "bogus"})
    assert r.status_code == 400
    r = client.post(f"/api/session/{sid}/export/docx",
                    json={"approved_indexes": [], "layout": "technical"})
    assert r.status_code == 200 and r.content[:2] == b"PK"


def test_validation():
    r = client.post("/api/analyze/text", json={"resume_text": "", "jd_text": ""})
    assert r.status_code == 400


def test_build_and_export_and_delete():
    d = _analyze()
    sid = d["session_id"]
    r = client.post(f"/api/session/{sid}/resume",
                    json={"approved_indexes": [], "confirmed_metrics": {}})
    assert r.status_code == 200
    assert "DANA RIVERA" in r.json()["ats_resume"]

    r = client.post(f"/api/session/{sid}/export/docx",
                    json={"approved_indexes": [], "confirmed_metrics": {}})
    assert r.status_code == 200
    assert r.content[:2] == b"PK"        # valid docx (zip)

    r = client.post(f"/api/session/{sid}/export/txt",
                    json={"approved_indexes": [], "confirmed_metrics": {}})
    assert r.status_code == 200

    r = client.delete(f"/api/session/{sid}")
    assert r.json()["deleted"]
    r = client.post(f"/api/session/{sid}/resume",
                    json={"approved_indexes": [], "confirmed_metrics": {}})
    assert r.status_code == 404          # user-controlled deletion works


def test_custom_edit_flow():
    """User edits a proposed text before approving — edit wins verbatim."""
    d = _analyze()
    sid = d["session_id"]
    idx = next(i for i, s in enumerate(d["suggestions"])
               if s["original"]
               and s["original"].startswith("Responsible"))
    my_edit = "Maintained and hardened the Jenkins CI pipeline (my wording)"
    r = client.post(f"/api/session/{sid}/resume",
                    json={"approved_indexes": [idx],
                          "edited_texts": {str(idx): my_edit}})
    assert r.status_code == 200
    assert my_edit in r.json()["ats_resume"]


def test_final_text_export_preserved():
    """User edits the preview as free text; export retains that content."""
    d = _analyze()
    sid = d["session_id"]
    custom = "DANA RIVERA\nCUSTOM SECTION\n- my hand-edited line"
    r = client.post(f"/api/session/{sid}/export/txt",
                    json={"approved_indexes": [], "final_text": custom})
    assert r.status_code == 200
    out = r.content.decode()
    assert "DANA RIVERA" in out and "CUSTOM SECTION" in out
    assert "my hand-edited line" in out


def test_document_build_and_structured_edit_export():
    """Build the structured doc, edit a section, export reflects the edit."""
    d = _analyze()
    sid = d["session_id"]
    b = client.post(f"/api/session/{sid}/document",
                    json={"approved_indexes": [], "layout": "technical",
                          "template": "classic"})
    assert b.status_code == 200
    body = b.json()
    doc = body["doc"]
    assert doc["name"] == "Dana Rivera"
    assert doc["experience"] and doc["skills"]
    assert body["preview_html"].startswith("<div")
    assert "TECHNICAL SKILLS" in body["text"]

    # edit a section in the structured doc
    doc["name"] = "DANA R. EDITED"
    doc["skills"].append("Rust")
    doc["experience"][0]["bullets"][0] = "My hand-written bullet"

    # live re-render reflects edits
    rr = client.post("/api/render", json={"doc": doc})
    assert "DANA R. EDITED" in rr.json()["text"]
    assert "Rust" in rr.json()["text"]
    assert "My hand-written bullet" in rr.json()["text"]

    # export the edited doc to each format
    for fmt, magic in (("txt", None), ("docx", b"PK"), ("pdf", b"%PDF")):
        r = client.post(f"/api/session/{sid}/export/{fmt}",
                        json={"approved_indexes": [], "doc": doc})
        assert r.status_code == 200, fmt
        if magic:
            assert r.content[:len(magic)] == magic, fmt
        else:
            assert b"DANA R. EDITED" in r.content


def test_render_is_stateless_and_ordered():
    doc = {"name": "A B", "email": "a@b.com", "summary": "S",
           "skills": ["Python"], "experience": [], "education": [],
           "certifications": [], "extras": [], "layout": "technical",
           "template": "modern"}
    r = client.post("/api/render", json={"doc": doc})
    assert r.status_code == 200
    txt = r.json()["text"]
    # technical layout: skills heading before (absent) experience; summary first
    assert txt.index("PROFESSIONAL SUMMARY") < txt.index("TECHNICAL SKILLS")


def test_docx_templates():
    d = _analyze()
    sid = d["session_id"]
    assert set(d["templates"]) == {"modern", "classic", "compact"}
    for tpl in ("modern", "classic", "compact"):
        r = client.post(f"/api/session/{sid}/export/docx",
                        json={"approved_indexes": [], "template": tpl})
        assert r.status_code == 200 and r.content[:2] == b"PK", tpl
    r = client.post(f"/api/session/{sid}/export/docx",
                    json={"approved_indexes": [], "template": "fancy"})
    assert r.status_code == 400


def test_metric_confirmation_flow():
    d = _analyze()
    sid = d["session_id"]
    sugs = d["suggestions"]
    idx = next(i for i, s in enumerate(sugs) if s["metric_opportunity"]
               and s["original"])
    confirmed = "Maintained CI pipeline in Jenkins across 12 services, " \
                "cutting build times by 30%"
    r = client.post(f"/api/session/{sid}/resume",
                    json={"approved_indexes": [idx],
                          "confirmed_metrics": {str(idx): confirmed}})
    assert r.status_code == 200
    assert confirmed in r.json()["ats_resume"]
