"""FastAPI application — resume optimization & ATS compatibility API."""
from __future__ import annotations

import io
import uuid

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from pydantic import BaseModel

from . import document, export, optimizer, pipeline
from .document import ResumeDoc
from .models import AnalysisResult, Suggestion

app = FastAPI(
    title="Resume Optimizer",
    description=("Truthful, explainable resume optimization and ATS "
                 "compatibility analysis. Scores are estimates, not "
                 "guarantees; no vendor's proprietary ranking algorithm is "
                 "reproduced."),
    version="0.1.1")

# No CORS middleware: the UI is served from this same origin. A wildcard
# policy would let any website open in the browser read the local career
# vault from localhost.

# in-memory session store (MVP; swap for PostgreSQL in production)
SESSIONS: dict[tuple[str, str], AnalysisResult] = {}


def _key(sid: str) -> tuple[str, str]:
    from . import career
    return (str(career.db_path()), sid)


def _store(sid: str, result: AnalysisResult) -> None:
    """Keep the analysis in memory and in the active profile, so it survives
    closing and reopening the app."""
    from . import career
    SESSIONS[_key(sid)] = result
    career.save('riq_session', dict(id=sid, result=result.model_dump(mode='json'), at=career.now()))
MAX_UPLOAD = 5 * 1024 * 1024


class AnalyzeTextRequest(BaseModel):
    resume_text: str
    jd_text: str
    job_title: str | None = None


class ApproveRequest(BaseModel):
    approved_indexes: list[int]
    confirmed_metrics: dict[int, str] = {}   # suggestion index -> user-supplied text
    edited_texts: dict[int, str] = {}        # suggestion index -> user's own
                                             # edit of the proposed text
    layout: str = "chronological"            # chronological | hybrid | technical
    template: str = "modern"                 # modern | classic | compact
    final_text: str | None = None            # user-edited full resume text;
                                             # when set, exported verbatim
    doc: ResumeDoc | None = None             # user-edited structured document;
                                             # when set, the source of truth


class RenderRequest(BaseModel):
    doc: ResumeDoc


def _layout_meta(result: AnalysisResult) -> dict:
    rec = optimizer.recommend_layout(result.job)
    return {
        "recommended_layout": rec,
        "layouts": {k: {"label": v["label"], "description": v["description"],
                        "order": v["order"], "recommended": k == rec}
                    for k, v in optimizer.LAYOUTS.items()},
        "templates": {k: {"label": v["label"],
                          "description": v["description"]}
                      for k, v in export.TEMPLATES.items()},
    }


def _apply_user_edits(result: AnalysisResult,
                      req: "ApproveRequest") -> list[Suggestion]:
    """Materialize the approved list with user edits and confirmed metrics.
    User edits always win (user_confirmed); nothing is applied unapproved."""
    approved: list[Suggestion] = []
    for i in req.approved_indexes:
        if not 0 <= i < len(result.suggestions):
            raise HTTPException(400, f"invalid suggestion index {i}")
        s = result.suggestions[i].model_copy(deep=True)
        if i in req.edited_texts and req.edited_texts[i].strip():
            s.proposed = req.edited_texts[i].strip()
            s.verification = "user_confirmed"
        if i in req.confirmed_metrics and req.confirmed_metrics[i].strip():
            s.proposed = req.confirmed_metrics[i].strip()
            s.verification = "user_confirmed"
            s.metric_opportunity = False
        approved.append(s)
    return approved


@app.get("/", response_class=HTMLResponse)
def index():
    import pathlib
    html = pathlib.Path(__file__).parent.parent / "static" / "index.html"
    return html.read_text()


@app.post("/api/analyze/text")
def analyze_text(req: AnalyzeTextRequest):
    if not req.resume_text.strip() or not req.jd_text.strip():
        raise HTTPException(400, "resume_text and jd_text are required")
    result = pipeline.analyze_text(req.resume_text, req.jd_text, req.job_title)
    sid = str(uuid.uuid4())
    _store(sid, result)
    return {"session_id": sid, **_layout_meta(result), **result.model_dump()}


@app.post("/api/analyze/upload")
async def analyze_upload(resume: UploadFile = File(...),
                         jd_text: str = Form(...),
                         job_title: str | None = Form(None)):
    data = await resume.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "File exceeds 5 MB limit")
    result = pipeline.analyze_bytes(data, resume.filename or "resume",
                                    jd_text, job_title)
    sid = str(uuid.uuid4())
    _store(sid, result)
    return {"session_id": sid, **_layout_meta(result), **result.model_dump()}


@app.post("/api/session/{sid}/resume")
def build_resume(sid: str, req: ApproveRequest):
    """Build the ATS resume applying ONLY user-approved (and user-edited)
    suggestions."""
    result = _session(sid)
    if req.layout not in optimizer.LAYOUTS:
        raise HTTPException(400, f"layout must be one of "
                                 f"{sorted(optimizer.LAYOUTS)}")
    approved = _apply_user_edits(result, req)
    text = optimizer.build_ats_resume(result.resume, result.job, approved,
                                      layout=req.layout)
    return {"ats_resume": text, "layout": req.layout,
            "layout_label": optimizer.LAYOUTS[req.layout]["label"]}


@app.post("/api/session/{sid}/document")
def build_document(sid: str, req: ApproveRequest):
    """Materialize the fully-editable structured document from the user's
    approved (and edited) suggestions, ready to load into the section editor."""
    result = _session(sid)
    if req.layout not in optimizer.LAYOUTS:
        raise HTTPException(400, f"layout must be one of "
                                 f"{sorted(optimizer.LAYOUTS)}")
    approved = _apply_user_edits(result, req)
    doc = document.build_doc(result.resume, result.job, approved,
                             layout=req.layout, template=req.template)
    lines = document.render_lines(doc)
    return {"doc": doc.model_dump(),
            "preview_html": document.to_html(lines, doc.template),
            "text": document.to_text(lines)}


@app.post("/api/render")
def render_preview(req: RenderRequest):
    """Re-render the live preview from an edited structured document.
    Stateless — used by the section editors on every change."""
    doc = req.doc
    if doc.template not in export.TEMPLATES:
        doc.template = "modern"
    if doc.layout not in document.LAYOUT_ORDER:
        doc.layout = "chronological"
    lines = document.render_lines(doc)
    return {"preview_html": document.to_html(lines, doc.template),
            "text": document.to_text(lines)}


class QualityRequest(BaseModel):
    doc: ResumeDoc


@app.post("/api/quality")
def quality_check(req: QualityRequest):
    """Published-guideline checklist (Harvard, LinkedIn, Resume.io) for the
    document exactly as it will export."""
    from . import guidelines
    doc = req.doc
    if doc.template not in export.TEMPLATES:
        doc.template = "modern"
    return guidelines.summary(guidelines.check(doc, doc.template))


def _lines_for_export(result: AnalysisResult, req: ApproveRequest):
    if req.doc is not None:
        return document.render_lines(req.doc), req.doc.template
    if req.final_text and req.final_text.strip():
        return document.lines_from_text(req.final_text), req.template
    approved = _apply_user_edits(result, req)
    doc = document.build_doc(result.resume, result.job, approved,
                             layout=req.layout, template=req.template)
    return document.render_lines(doc), req.template


@app.post("/api/session/{sid}/export/{fmt}")
def export_resume(sid: str, fmt: str, req: ApproveRequest):
    result = _session(sid)
    lines, template = _lines_for_export(result, req)
    if template not in export.TEMPLATES:
        raise HTTPException(400, f"template must be one of "
                                 f"{sorted(export.TEMPLATES)}")
    if fmt == "txt":
        return StreamingResponse(
            io.BytesIO(document.to_text(lines).encode("utf-8")),
            media_type="text/plain",
            headers={"Content-Disposition": "attachment; filename=resume.txt"})
    if fmt == "docx":
        return StreamingResponse(
            io.BytesIO(export.to_docx(lines, template=template)),
            media_type=("application/vnd.openxmlformats-officedocument"
                        ".wordprocessingml.document"),
            headers={"Content-Disposition": "attachment; filename=resume.docx"})
    if fmt == "pdf":
        return StreamingResponse(
            io.BytesIO(document.to_pdf(lines, template=template)),
            media_type="application/pdf",
            headers={"Content-Disposition": "attachment; filename=resume.pdf"})
    raise HTTPException(400, "fmt must be txt, docx, or pdf")


@app.delete("/api/session/{sid}")
def delete_session(sid: str):
    """User-controlled data deletion."""
    from . import career
    SESSIONS.pop(_key(sid), None)
    with career.db() as con:
        con.execute("DELETE FROM records WHERE id=? AND kind='riq_session'", (sid,))
    return {"deleted": True}


def _session(sid: str) -> AnalysisResult:
    k = _key(sid)
    if k not in SESSIONS:
        from . import career
        try:
            rec = career.get('riq_session', sid)
        except HTTPException:
            raise HTTPException(404, "session not found or deleted")
        SESSIONS[k] = AnalysisResult(**rec['result'])
    return SESSIONS[k]


@app.get("/api/session/{sid}")
def get_session(sid: str):
    """Reopen a saved analysis (used when the app is reopened)."""
    result = _session(sid)
    return {"session_id": sid, **_layout_meta(result), **result.model_dump()}

# CareerOS persistence and workflow, alongside the existing Resume Studio.
from .career import router as career_router
app.include_router(career_router)
from .letters import router as letters_router
app.include_router(letters_router)
from .unistudio import router as uni_router
app.include_router(uni_router)
from .sync import router as sync_router
app.include_router(sync_router)
from . import accounts
app.include_router(accounts.router)
from . import assistant
app.include_router(assistant.router)


@app.on_event("startup")
def _start_reminders():
    assistant.start_notifier()

import os as _os
from fastapi import Request
from fastapi.responses import JSONResponse


from . import appearance
app.include_router(appearance.router)


@app.middleware("http")
async def same_origin_only(request: Request, call_next):
    """Block other websites open in the browser from changing local data."""
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        from urllib.parse import urlparse
        origin = request.headers.get("origin")
        if request.headers.get("sec-fetch-site") == "cross-site" or (
                origin and urlparse(origin).hostname not in ("127.0.0.1", "localhost")):
            return JSONResponse({"detail": "Blocked a request from another website"}, status_code=403)
    return await call_next(request)


@app.middleware("http")
async def active_profile(request: Request, call_next):
    """Route every request to the active profile's data."""
    if _os.environ.get("CAREEROS_DB"):
        return await call_next(request)
    p = accounts.resolve(request)
    path = request.url.path
    open_paths = ("/api/accounts", )
    if path.startswith("/api/") and p is None and (not path.startswith(open_paths) or path.startswith("/api/accounts/state")):
        return JSONResponse({"detail": "profile_required"}, status_code=401)
    tok = accounts.CURRENT.set(p)
    try:
        return await call_next(request)
    finally:
        accounts.CURRENT.reset(tok)


@app.get("/assets/{name}")
def asset(name: str):
    import pathlib
    allowed = {"profiles.js": "application/javascript", "customize.js": "application/javascript", "assistant.js": "application/javascript"}
    if name not in allowed:
        raise HTTPException(404, "not found")
    return FileResponse(pathlib.Path(__file__).parent.parent / "static" / name, media_type=allowed[name],
                        headers={"Cache-Control": "no-cache"})

@app.get('/career', response_class=HTMLResponse)
def career_workspace():
    from pathlib import Path
    return (Path(__file__).parent.parent / 'static' / 'career.html').read_text()
