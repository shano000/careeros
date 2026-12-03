# CareerOS — Truthful Resume Optimization & ATS Compatibility Platform

[![tests](https://github.com/shano000/careeros/actions/workflows/tests.yml/badge.svg)](https://github.com/shano000/careeros/actions/workflows/tests.yml)

A truthful, explainable resume-vs-job analysis engine with an ATS
compatibility simulator, evidence-grounded optimization suggestions, a
review-and-approve workflow, and DOCX/TXT export. No fabricated skills,
metrics, dates, or employment — ever.

## Quick start

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
# open http://localhost:8000
pytest tests/          # 91 tests incl. adversarial cases
```

Paste or upload a resume (PDF/DOCX/TXT), paste a job description, click
Analyze. Review each suggested change (original, proposed, reason, evidence,
priority, verification status), approve what you want, then build/export the
ATS-optimized resume.

## What's implemented (MVP, Phases 2–5 of the roadmap)

| Capability | Module |
|---|---|
| PDF/DOCX/TXT extraction + format-risk flags (tables, columns, headers/footers, hidden text, images, exotic bullets) | `app/extraction.py` |
| Section/contact/experience/education/skills parsing, ATS plain-text preview, parsing confidence | `app/resume_parser.py` |
| JD intelligence: mandatory vs preferred, years, degrees, clearance, importance scoring (repetition capped), keyword classification | `app/jd_parser.py` |
| Hybrid matching: exact → synonym/acronym → fuzzy (≥90), degree-level equivalence, years validation, recency, transferable adjacency | `app/matching.py`, `app/taxonomy.py` |
| Transparent 100-point scoring with per-subscore explanations + risk report | `app/scoring.py` |
| Gap analysis: disqualifying / addressable / transferable / genuine, ethical next steps, mandatory gaps never concealed | `app/gaps.py` |
| ATS simulator: 11 configurable profiles (Workday, Greenhouse, Lever, iCIMS, Taleo, SuccessFactors, SmartRecruiters, Ashby, ADP, UKG, BambooHR) + cross-ATS score, with explicit disclaimers | `app/ats.py` |
| Integrity checks: keyword stuffing, hidden text, JD plagiarism, prompt injection, date conflicts, duplicate roles | `app/integrity.py` |
| Optimization: terminology alignment ("AWS (Amazon Web Services)"), weak-opener rewrites, **metric opportunities that ask instead of invent**, implied-skill detection with quoted evidence, structure advice; approved-changes-only build; recruiter 6s/30s/2min simulation | `app/optimizer.py` |
| **Resume Studio**: structured, fully-editable document (contact, summary, skills, experience+bullets, education, certs, extras) with a **live page preview** that is exactly what downloads | `app/document.py`, `static/index.html` |
| Single kind-based renderer → identical output across **plain text, HTML preview, DOCX, and PDF**; 3 ATS-safe templates × 3 layouts | `app/document.py`, `app/export.py` |
| Modern commercial-style web UI (light theme, score ring, toggles, two-pane studio) | `static/index.html` |
| REST API + review/approve + studio render + DOCX/PDF/TXT export + user-controlled deletion | `app/main.py` |

## Scoring methodology (100 points)

| Subscore | Pts | Formula |
|---|---|---|
| Parsing & format | 15 | (15 − 4·errors − 1.5·warnings) × parsing_confidence |
| Required qualifications | 20 | 20 × Σ(importance·confidence over matched mandatory) / Σ(importance) |
| Skills alignment | 15 | same, over hard skills/tools/certs |
| Experience & seniority | 15 | 15 × min(years_have/years_required, 1), floor 0.2; overqualification noted |
| Achievements | 15 | 15 × (0.6·quantified_ratio + 0.4·action_verb_ratio) |
| Responsibility alignment | 10 | 10 × share of JD responsibilities with ≥40% vocabulary overlap |
| Readability | 5 | penalties: length, missing name/summary/skills |
| Writing quality | 5 | penalties: weak openers, >40-word bullets, first person |

Requirement importance = base (0.45 mandatory / 0.25 preferred) + capped
repetition (≤0.15) + in-responsibilities (0.15) + early placement (0.05) +
specificity (certs/regulatory +0.15) − soft-skill discount. Repetition alone
cannot dominate. The final score is explicitly **not** presented as a
guarantee of selection.

## Competitive positioning (researched July 2026)

| Feature | Jobscan | Teal | Rezi | Resume Worded | **This platform** |
|---|---|---|---|---|---|
| Keyword match report | ✅ deep | ◐ | ◐ | ◐ | ✅ importance-weighted, per-match evidence |
| Per-ATS simulation | ◐ generic | ◐ templates | ◐ formatting | ✗ | ✅ 11 configurable profiles + disclaimers |
| Explainability (why each point) | ◐ | ✗ | ✗ | ◐ | ✅ every subscore itemized |
| Truthfulness controls / provenance | ✗ | ✗ | ✗ | ✗ | ✅ verification status, no invented metrics, approval-gated edits |
| Gap classification + ethical advice | ✗ | ✗ | ✗ | ✗ | ✅ 4-type taxonomy |
| Adversarial detection (stuffing, hidden text, injection) | ◐ | ✗ | ✗ | ✗ | ✅ |
| Price | $49.95/mo | free tier strong | $149 lifetime | freemium | open source MVP |

## Architecture

```
static/index.html ──► FastAPI (app/main.py)
                        └─ pipeline.py
                            ├─ extraction.py  (PDF/DOCX/TXT + format flags)
                            ├─ resume_parser.py / jd_parser.py  (deterministic rules)
                            ├─ integrity.py   (adversarial checks)
                            ├─ matching.py ── taxonomy.py  (hybrid layers)
                            ├─ gaps.py / scoring.py / ats.py
                            ├─ optimizer.py   (suggestions, recruiter sim, builds)
                            └─ export.py      (TXT / DOCX)
```

Deterministic rules handle all parsing, matching, scoring, and compliance
(auditable, reproducible). An LLM layer (Claude API) slots into
`optimizer.py` for richer rewrites/cover letters — with structured output
validated against the career record so unsupported claims are rejected
(verification statuses: verified / user_confirmed / reworded /
needs_confirmation / unsupported).

### Production database schema (PostgreSQL + pgvector)

```
users(id, email, auth_provider, created_at, data_retention_days, ai_training_opt_in)
documents(id, user_id→users, kind[resume|cover|review|...], filename, storage_key,
          sha256, uploaded_at, deleted_at)
career_items(id, user_id, source_document_id→documents, org, title, start_date,
             end_date, industry, seniority, verification_status, confidence,
             source_citation, embedding vector(1536))
career_item_bullets(id, career_item_id→career_items, text, skills text[],
                    metrics jsonb, verification_status)
jobs(id, user_id, title, company, jd_text, url, parsed jsonb, created_at)
analyses(id, user_id, job_id→jobs, resume_document_id, score jsonb,
         matches jsonb, gaps jsonb, created_at)
suggestions(id, analysis_id→analyses, original, proposed, reason, priority,
            verification_status, user_action[accepted|rejected|edited|locked],
            confirmed_metric_text)
applications(id, user_id, job_id, resume_version_id, status, submitted_at,
             interviews jsonb, outcome, notes)
audit_log(id, user_id, action, entity, entity_id, at)
```

## Privacy, security & fairness (design + MVP hooks)

Implemented in MVP: user-controlled deletion endpoint, 5 MB upload cap, no
third-party calls, prompt-injection detection in uploaded documents, scoring
uses only qualification signals (no name/photo/demographic features enter
any formula). Production plan: TLS + at-rest encryption, OAuth/OIDC auth,
RBAC, audit logging, malware scanning on upload, configurable retention,
explicit AI-training opt-in, no sale of resume data, and a blind-review mode
that redacts name/address/photo before analysis.

## Roadmap (phases; MVP = 2–5 done)

1. **Research & spec** ✅ (this README + competitive matrix)
2. **Parsing & structured data** ✅
3. **Matching & scoring** ✅
4. **Resume optimization** ✅ (rule-based; LLM assist next)
5. **ATS compatibility testing** ✅
6. **Career vault** — multi-document ingestion, RAG retrieval of omitted
   experience (pgvector), provenance per bullet
7. **Supporting documents** — cover letter, outreach, STAR stories,
   interview prep (LLM, grounded in vault, approval-gated)
8. **Application management** — tracking dashboard, conversion analytics
   (correlation ≠ causation labeling)
9. **Hardening** — authn/z, encryption, OCR fallback (tesseract), URL/job
   scraping, DOC/RTF/HTML/image inputs, PDF export, i18n dates, eval suite
   expansion (multi-column, academic CV, executive, multilingual corpora)

## Tests

`tests/test_pipeline.py` — parsing, JD extraction, synonym/acronym matching,
no-false-positive checks, gap classification, score structure, **no-invented-
metrics invariant**, approved-changes-only builds, plus adversarial: keyword
stuffing, prompt injection, JD plagiarism, conflicting dates, concealed
mandatory gaps. `tests/test_api.py` — API contract, export fidelity (valid
DOCX), deletion, metric-confirmation flow. Run: `pytest tests/`.

## Honest limitations

ATS profiles approximate publicly observed behaviors — no vendor algorithm is
reproduced and none is claimed. Scores estimate alignment, not outcomes.
OCR, URL scraping, semantic embeddings, cover letters, vault, and dashboard
are roadmap items (6–9), not in this MVP.

## CareerOS persistent workflow upgrade

Open **http://127.0.0.1:8000/career** for the persistent Career Vault, job import,
evidence matching, resume/proposal drafts, review, exports and application tracker.
The original Resume Studio remains at `/`.

From this existing project directory:

```bash
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
.venv/bin/python -m pytest tests -q
```

If the existing virtual environment is unavailable, create one and install the
existing `requirements.txt`, then use that Python. Default database:
`profile/careeros.sqlite3`; override with `CAREEROS_DB=/absolute/path/database.sqlite3`.
Back up this file along with your documents.

Two portfolio PDFs were loaded as **unverified** source records. Review their
extracted text in Career Vault, then import and verify your actual resume.
LinkedIn/website/GitHub content can be supplied through upload or paste.
Select verified evidence, import a pasted job or supported Greenhouse/Lever URL,
build a draft, edit its document JSON, save, review the flags, explicitly approve,
and export. Application status updates never submit anything externally.

**Current verification: 79 tests pass.** The earlier roadmap reflects the original
MVP; consult `CAREEROS_AUDIT.md` for the upgrade's actual implementation, changed
files, testing and limitations. Matching remains rule-based. New CareerOS exports
are approval-gated; legacy studio exports retain their original behavior. Local,
single-user use only; production authentication and encryption are unfinished.


## Tailoring update (2026-11-25)

- Base source can be a verified resume or a full LinkedIn profile. The vault holds `profile/master_resume.txt` (every line from LinkedIn or the portfolio PDFs) and `profile/linkedin/linkedin_profile_2026-11-25.txt`.
- Tailoring now **selects** as well as reorders. A role is kept only when it overlaps the posting (relevance >= 3) or is current. Each kept role shows its strongest 2-4 bullets, and skills are capped at 14 with matched ones first. Dropped roles are recorded on the draft (`tailoring.dropped_roles`) and shown in the UI.
- "Selected projects" adds up to 3 verbatim sentences from verified supporting sources, which keeps them grounded.
- Exports are named `<Name>_<Employer>_<Title>.<ext>` and a copy is saved to `output/<same name>/` (override with `CAREEROS_OUTPUT`).
- Wildcard CORS was removed. The API answers only to its own page.

## ResumeIQ standards in CareerOS (2026-11-25)

Every tailored draft is rendered exactly as it exports, re-read by the ResumeIQ
analyzer (`app/standards.py`) and checked against 9 plain-language standards
(readable by hiring software, contact basics, must-haves shown, target role
named, skills wording, numbers, day-to-day duties, writing, skimmability).
The build compares the tailored draft with the untailored resume and:

- restores a dropped role or a measured bullet when trimming cost points;
- adds a skill only when a bullet on the draft already shows it;
- names the target role in the summary ("Target role: …").

The review step re-measures on every save and lists ResumeIQ's fixes;
`POST /api/career/drafts/{id}/fix` applies one the user chooses and clears approval.
Dates now render as "Dec 2023" and parse back correctly.

## Published resume guidelines (2026-11-26)

`app/guidelines.py` checks every resume, as exported, against 21 rules that
recur across Harvard's Mignone Center for Career Success, LinkedIn's
ATS-resume guidance and Resume.io's ATS template guides (each rule is tagged
with its sources): contact details and LinkedIn link, nothing personal or
"references", one page, ≥0.75" margins, 10–12 pt, standard headings, a 2–4
line summary, 5–20 skills, education with dates, title/employer/location/dates
on every job, newest first, last 10 years, 2–5 bullets, action verbs, no
pronouns or passive voice, ≤30-word bullets, numbers, no informal
abbreviations, consistent punctuation.

- CareerOS builds apply them: headline under the name, newest-first ordering,
  trimming least-relevant content to fit one page, acronyms spelled out once.
- All templates now use ≥0.75" margins and ≥10 pt contact text.
- `POST /api/quality` powers the live checklist in the ResumeIQ editor; the
  CareerOS review step shows the same checklist.

## Cover letters (CareerOS step 5)

`app/letters.py`: a one-page letter per job, built from the tailored resume
draft's facts (verbatim bullets wrapped in framing sentences). Checklist from
Harvard career services guidance: contact + date, named recipient, opening that
names role and organization, a personal reason for this employer, one or two
evidence paragraphs, closing that asks to talk and thanks the reader, not
overusing "I", factual tone, no placeholders, same template as the resume.
Wording the user adds is flagged; export requires approval.
API: `POST /api/career/jobs/{id}/letter`, `GET|PUT /api/career/letters/{id}`,
`GET …/review`, `POST …/approve`, `GET …/export/{pdf|docx|txt}`.

## UniStudio (/uni)

`app/unistudio.py`: university-standard academic CV built from the verified
vault: education first; research, teaching, professional and leadership roles
classified from titles; LinkedIn activities, memberships and certifications.
Users add research interests, publications/presentations (APA, IEEE, MLA or
Chicago, own name in bold) and references (printed last). Name and page number
on every page. Checklist from Harvard GSAS and UW Career & Internship Center CV
guidance. API: `POST /api/uni/build`, `GET|PUT /api/uni/cvs/{id}`,
`POST /api/uni/render`, `POST /api/uni/export/{fmt}`.

## Vault sync and Career path (CareerOS step 2)

`app/sync.py`.
- **Add to your profile** (`POST /api/career/updates`, must be confirmed
  accurate): skills, results for an existing job, new roles, job location/date
  fixes, certifications, education, projects. They are merged into the verified
  base resume as a derived vault source ("Base resume + your profile updates").
- **Automatic sync** runs in the background whenever an update is added or
  removed or a source is verified: unapproved, unedited resume drafts and
  untouched cover letters are rebuilt in place; approved or edited ones are
  flagged "Update available" (rebuild on request); academic CVs get new vault
  items added without changing anything the user wrote. Set
  `CAREEROS_AUTOSYNC=0` to disable (tests do). Status: `GET /api/career/sync/status`.
- **Career path** (`GET /api/career/path`): seven paths scored by how many of
  their core skills the vault shows (with quoted evidence), how many tracked
  jobs fit each, a recommended path, the skills tracked jobs ask for that the
  vault doesn't show, most-requested skills, best-aligned jobs, and growth
  since the previous snapshot.

## Profiles and saved progress

`app/accounts.py`, `static/profiles.js` (shared by ResumeIQ, CareerOS, UniStudio).
- **Profiles**: one per person or per career direction. Each has its own
  database (`profile/accounts/<id>/careeros.sqlite3`; the original profile keeps
  `profile/careeros.sqlite3`) and output folder. Create, switch, rename, add or
  change a passcode, and remove from the avatar menu at the top right. A new
  profile can start with a copy of the current verified vault (jobs and drafts
  aren't copied). Passcodes are PBKDF2-hashed and lock the profile in the app;
  they don't encrypt files. Removing a profile moves its data to
  `profile/accounts/.removed/` (recoverable).
- **Saved progress**: everything is stored on disk per profile. The app also
  remembers the step you were on, the open draft/letter/CV, unsaved edits, and
  ResumeIQ analyses (now persisted, `GET /api/session/{id}`), and shows a
  "Welcome back" note when you reopen it.
- **Open / Stop**: double-click `Open CareerOS.command` to start the local
  server and open the app; `Stop CareerOS.command` stops it.

## Make it yours (themes, backgrounds, layout, profile, music)

`static/customize.js` + `app/appearance.py`, saved per profile.
- **Look**: Auto/Light/Dark, six scenes (Paper, Slate, Midnight, Forest, Dusk,
  Sand), accent color (presets or any color), corners, heading font.
- **Background**: six gradient presets or your own photo (re-encoded on save,
  metadata stripped), with Soften / Blur / Glass sliders.
- **Layout**: "Rearrange this page" lets you drag boxes between positions and
  columns; each page remembers its arrangement. Page width and spacing.
- **Profile**: photo, name, role, tagline, profile color.
- **Music** (button at bottom left): play/pause/skip the Spotify or Apple Music
  desktop app (macOS asks once to allow control), save Spotify / Apple Music /
  YouTube / SoundCloud links that play in a mini player window that keeps going
  across pages, and offline focus sounds.
- Requests that change data are refused when they come from another website.

## Desktop app

`packaging/build_app.sh` builds `dist/CareerOS.app` (native window via
pywebview, icon from `packaging/make_icon.py`). The app runs the code and data
on this drive, so code changes don't need a rebuild; the drive must be
connected. Log: `~/Library/Logs/CareerOS.log`.
