# CareerOS workspace audit and upgrade

## Located system and preservation

Existing project: `/Volumes/Backup Plus/resume-optimizer`.
No `.git` directory or parent repository on the mounted volume; `git status` fails with “not a git repository”. No tracked/untracked classification or historical diff is available. No existing project files were discarded. Development used a working copy of this project at `/Users/france/careeros-work/existing`.

Pre-change backup: `/Users/france/careeros-work/backups/resume-optimizer-original.tgz`. Includes original application, UI, tests, requirements, README and data directories; excludes virtual environment and Python bytecode. Original `profile`, `jobs`, `output` directories contained no non-metadata files.

## Architecture before changes

- Python FastAPI REST server (`app/main.py`), Pydantic models, Uvicorn.
- Vanilla JavaScript/HTML/CSS in `static/index.html`; existing blue/light design, structured Resume Studio, live HTML preview.
- In-memory analysis sessions; no implemented database. README PostgreSQL/pgvector schema is a design proposal.
- PDF extraction with pdfplumber, DOCX extraction/rendering with python-docx, PDF generation with ReportLab; rapidfuzz matching.
- Parsers and taxonomy feed matching, gap classification, weighted scoring, integrity checks, approximate ATS profiles and rule-based suggestions.
- Existing output uses canonical kind/text lines across HTML, DOCX, PDF and text. HTML and file content share this representation; page breaks and typography are not guaranteed identical.
- Tests before modification: 53 passed. README's “24 tests” and PDF roadmap descriptions are stale.
- No configured LLM/embedding service, authentication, encryption, persistent vault, job URL ingestion, application management, OCR or account integrations.

## Existing solution preflight

Reused this app's extraction, matching, templates, renderers, dependencies and design rather than replacing the app. SQLite from Python's standard library supplies local persistence. Public posting import follows Greenhouse's Job Board API and Lever's Postings API; no browser scraping or submission API is used.

API references:
- https://docs.greenhouse.io/job-board.html
- https://github.com/lever/postings-api

## Implemented workflow

`/career` offers source upload/paste → explicit source verification → job import → saved analysis and source citations → tailored resume or evidence-based proposal → editable JSON document and HTML preview → quality flags and explicit approval → DOCX/PDF/TXT download → persistent application status/history.

`app/career.py` adds SQLite-backed source, job, draft and application records. Source text has a SHA256 fingerprint, origin, verification state and review timestamp. Two discovered portfolio PDFs are imported as **unverified** evidence. No resume/LinkedIn export or verified website/GitHub identity was found in the inspected project or portfolio directory; sample Dana Rivera data is only a test fixture and is not imported as the user's career.

Tailoring ranks existing skills and bullets by recognized job relevance; it does not invent rewrites or infer employment from portfolio projects. Selected supplemental sources produce separately cited matches. Proposals contain source quotations, with commercial scope/rates/timing explicitly left for agreement.

Quality review flags unsupported/reworded content and changed document fields, missing mandatory qualifications and eligibility lines. Approval is tied to the saved document hash; edits clear it and revoking source verification blocks export. Explicitly confirming edits is a user attestation, not independent verification. No software can establish the factual truth of arbitrary user input.

Application tracker stores employer/title, compensation, deadline and status events with timestamps/resume hash. “Submitted” requires explicit confirmation of a manual external submission. This app sends no applications.

Public URL import supports `boards.greenhouse.io`, `job-boards.greenhouse.io`, and global `jobs.lever.co` posting paths, using fixed API hosts, no redirects, timeout and a response size cap. Other URLs are stored as provenance alongside pasted text. Metadata such as compensation and deadlines can be edited at job creation and is not reliably inferred from listing text.

## Files changed

- `app/main.py`: include CareerOS router; serve `/career`.
- `app/career.py`: new local persistence and workflow API.
- `static/index.html`: link to CareerOS; existing studio retained.
- `static/career.html`: new workflow interface using existing visual conventions.
- `tests/test_career.py`: new workflow, provenance, review, export and URL tests.
- `profile/careeros.sqlite3`: two unverified portfolio source records.
- `README.md`: upgraded run instructions and limitations.
- `CAREEROS_AUDIT.md`: this audit.

## Verification

62 pytest tests pass (53 original + 9 new). New tests exercise unverified-source blocking; persistent full workflow; approval before export; DOCX and PDF text extraction; manual submission confirmation; edits invalidating approval; changed companies and unsupported skills flagged; source verification revocation; LinkedIn CSV upload; URL host restrictions; mocked public API import; proposal quotes tracing to sources. JavaScript syntax checked with `node --check`.

Public API ingestion is tested with mocked HTTP responses, not a live employer posting. Browser interaction, accessibility and visual pagination have not been manually verified. Existing Starlette/httpx deprecation warning remains.

## Remaining work and limits

- Human review of the imported PDFs and a real verified resume is needed before generating a personal resume. No independent verification of credentials or achievements.
- LinkedIn CSV/JSON exports, website and GitHub text can be imported; account sync, structured ZIP export import and automatic profile discovery are not implemented.
- Matching is rule-based, with a limited taxonomy; semantic AI, embeddings, cross-source fact reconciliation and conflict resolution remain future work. Supplemental evidence is not automatically inserted into resume roles.
- Resume editor is JSON-based; the pre-existing studio offers richer section editing but its older session API is independent of the new persistent approval workflow.
- Legacy export endpoints remain as before and are not gated by CareerOS review. No endpoint in either workflow submits applications.
- Proposal generation is a conservative quoted-evidence draft, not a full negotiated statement of work.
- Tracker has status history; interviews/offers are statuses rather than dedicated scheduling objects. Jobs/sources do not yet have edit/delete controls, or duplicate detection.
- Intended for a single user on loopback. No login, encryption, cloud deployment hardening, retention tools or multi-user isolation. Existing broad development CORS remains. Do not expose publicly.
- Existing dependency minimums are unpinned; no new third-party dependencies introduced.
