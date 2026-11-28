"""CareerOS local AI — free, on-device helpers backed by Ollama.

Drop-in module for app/ (copy to app/ai_local.py). No paid services, nothing
leaves the machine except the fetch of the page/repo the user asked for.

Pieces:
  fetch_source(url_or_path) -> {"kind", "title", "text", "url"}
      job-posting / portfolio / any website  (trafilatura if installed, else stdlib)
      github.com/<user> or /<user>/<repo>    (public GitHub REST API + READMEs)
      linkedin.com                           (not scraped — LinkedIn blocks it and
                                              forbids it; asks for the "Save to PDF"
                                              export, which is then read like any PDF)
      local .pdf / .docx / .txt / .md
  extract_job(text)            -> structured job posting
  extract_profile(text, kind)  -> skills / projects / roles found in a portfolio, repo, profile
  suggest_resume_fixes(resume, job_text=None) -> evidence-checked rewrite suggestions
  suggest_career_paths(profile_text) -> career tracks beyond job-title search

Rule carried from CareerOS: never fabricate. Every fix is checked so it adds no
number, employer or skill that isn't already in the resume; failing ones are dropped.
"""
from __future__ import annotations

import json
import os
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

import httpx

OLLAMA_URL = os.environ.get("CAREEROS_OLLAMA_URL", "http://127.0.0.1:11434")
MODEL = os.environ.get("CAREEROS_AI_MODEL", "qwen3:4b-instruct")
MAX_CHARS = 12000  # keeps prompts inside a 4B model's comfortable context
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) CareerOS-local/1.0"


class AIUnavailable(RuntimeError):
    pass


# ---------------------------------------------------------------- model
def status() -> dict:
    try:
        r = httpx.get(f"{OLLAMA_URL}/api/tags", timeout=3)
        names = [m["name"] for m in r.json().get("models", [])]
        return {"running": True, "model": MODEL, "installed": MODEL in names, "models": names}
    except Exception:
        return {"running": False, "model": MODEL, "installed": False, "models": []}


def _chat(system: str, user: str, *, as_json: bool = True, timeout: float = 240) -> dict | str:
    body = {
        "model": MODEL,
        "stream": False,
        "options": {"temperature": 0.1, "num_ctx": 8192}, "keep_alive": "30m",
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }
    if as_json:
        body["format"] = "json"
    try:
        r = httpx.post(f"{OLLAMA_URL}/api/chat", json=body, timeout=timeout)
        r.raise_for_status()
    except httpx.HTTPError as e:
        raise AIUnavailable(
            f"Local AI not reachable at {OLLAMA_URL} ({e.__class__.__name__}). "
            "Open the Ollama app, or run `ollama serve`."
        ) from e
    content = r.json()["message"]["content"]
    if not as_json:
        return content.strip()
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", content, re.S)
        return json.loads(m.group(0)) if m else {}


def chat_stream(system: str, messages: list[dict], timeout: float = 300):
    """Yield the reply a piece at a time (plain text, not JSON)."""
    body = {"model": MODEL, "stream": True, "options": {"temperature": 0.4, "num_ctx": 8192}, "keep_alive": "30m",
            "messages": [{"role": "system", "content": system}, *messages]}
    try:
        with httpx.stream("POST", f"{OLLAMA_URL}/api/chat", json=body, timeout=timeout) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line:
                    continue
                part = json.loads(line)
                if piece := part.get("message", {}).get("content"):
                    yield piece
                if part.get("done"):
                    break
    except httpx.HTTPError as e:
        raise AIUnavailable(
            f"Local AI not reachable at {OLLAMA_URL}. Open the Ollama app, or run `ollama serve`."
        ) from e


# ---------------------------------------------------------------- fetching
class _TextHTML(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header", "form"}

    def __init__(self):
        super().__init__()
        self.parts, self.title, self._skip, self._in_title = [], "", 0, False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        if tag == "title":
            self._in_title = True
        if tag in {"p", "li", "br", "h1", "h2", "h3", "h4", "tr", "div"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skip:
            self.parts.append(data)


def _html_to_text(html: str) -> tuple[str, str]:
    title = ""
    # job boards often embed the full posting as schema.org JobPosting JSON-LD
    for blob in re.findall(r'<script[^>]+ld\+json[^>]*>(.*?)</script>', html, re.S | re.I):
        try:
            data = json.loads(blob.strip())
        except Exception:
            continue
        for item in data if isinstance(data, list) else data.get("@graph", [data]):
            if isinstance(item, dict) and item.get("@type") == "JobPosting":
                p = _TextHTML()
                p.feed(item.get("description", ""))
                org = (item.get("hiringOrganization") or {}).get("name", "")
                head = f"{item.get('title', '')}\n{org}\n"
                return item.get("title", ""), head + re.sub(r"\n\s*\n+", "\n", "".join(p.parts))
    try:
        import trafilatura  # optional, better boilerplate removal

        text = trafilatura.extract(html, include_tables=True) or ""
        meta = trafilatura.extract_metadata(html)
        title = (meta.title if meta else "") or ""
        if len(text) > 200:
            return title, text
    except ImportError:
        pass
    p = _TextHTML()
    p.feed(html)
    text = re.sub(r"[ \t]+", " ", "".join(p.parts))
    return (title or p.title).strip(), re.sub(r"\n\s*\n+", "\n", text).strip()


def _read_file(path: Path) -> str:
    suf = path.suffix.lower()
    if suf == ".pdf":
        import pdfplumber

        with pdfplumber.open(path) as pdf:
            return "\n".join(pg.extract_text() or "" for pg in pdf.pages)
    if suf == ".docx":
        import docx

        return "\n".join(p.text for p in docx.Document(path).paragraphs)
    return path.read_text(errors="ignore")


def _github(path_parts: list[str], client: httpx.Client) -> dict:
    api = "https://api.github.com"
    hdr = {"Accept": "application/vnd.github+json", "User-Agent": "CareerOS-local"}
    if tok := os.environ.get("GITHUB_TOKEN"):
        hdr["Authorization"] = f"Bearer {tok}"

    def readme(full):
        r = client.get(f"{api}/repos/{full}/readme", headers={**hdr, "Accept": "application/vnd.github.raw"})
        return r.text[:3000] if r.status_code == 200 else ""

    if len(path_parts) >= 2:  # a single repo
        full = "/".join(path_parts[:2])
        r = client.get(f"{api}/repos/{full}", headers=hdr)
        r.raise_for_status()
        j = r.json()
        langs = list(client.get(f"{api}/repos/{full}/languages", headers=hdr).json().keys())
        text = (f"Repository: {full}\nDescription: {j.get('description') or ''}\n"
                f"Languages: {', '.join(langs)}\nTopics: {', '.join(j.get('topics', []))}\n"
                f"README:\n{readme(full)}")
        return {"kind": "github_repo", "title": full, "text": text}
    user = path_parts[0]
    u = client.get(f"{api}/users/{user}", headers=hdr)
    u.raise_for_status()
    repos = client.get(f"{api}/users/{user}/repos?sort=pushed&per_page=30", headers=hdr).json()
    repos = [x for x in repos if not x.get("fork")]
    lines = [f"GitHub user: {user}", f"Bio: {u.json().get('bio') or ''}", "Repositories:"]
    for x in repos[:15]:
        lines.append(f"- {x['name']} [{x.get('language') or '-'}] {x.get('description') or ''}"
                     f" (topics: {', '.join(x.get('topics', []))})")
    for x in sorted(repos, key=lambda x: x.get("stargazers_count", 0), reverse=True)[:3]:
        lines.append(f"\nREADME of {x['name']}:\n{readme(x['full_name'])[:1500]}")
    return {"kind": "github_user", "title": user, "text": "\n".join(lines)}


class FetchError(ValueError):
    pass


MAX_BYTES = 4 * 1024 * 1024


def _public_host(host: str) -> None:
    """Refuse anything that isn't a public internet address, so a pasted link can
    never reach this Mac, the CareerOS server itself, or the home network."""
    import ipaddress
    import socket

    if not host:
        raise FetchError("That link has no website name")
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        raise FetchError(f"Couldn't find the website {host}")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if not ip.is_global or ip.is_multicast:
            raise FetchError("CareerOS only reads public websites")


def _get(c: httpx.Client, url: str) -> httpx.Response:
    """GET with redirects followed by hand, re-checking every hop."""
    for _ in range(6):
        u = urlparse(url)
        if u.scheme not in ("http", "https") or u.username or u.password:
            raise FetchError("Use an ordinary http(s) link")
        _public_host(u.hostname or "")
        with c.stream("GET", url) as r:
            if r.is_redirect and r.headers.get("location"):
                url = str(r.url.join(r.headers["location"]))
                continue
            if r.status_code in (401, 403, 429, 999):
                raise FetchError("That site blocks automatic reading. Copy the text and paste it instead.")
            r.raise_for_status()
            body = b""
            for chunk in r.iter_bytes():
                body += chunk
                if len(body) > MAX_BYTES:
                    raise FetchError("That page is too large (over 4 MB)")
            hdrs = {k: v for k, v in r.headers.items() if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")}
            return httpx.Response(r.status_code, headers=hdrs, content=body, request=r.request)
    raise FetchError("Too many redirects")


def fetch_source(src: str, allow_files: bool = False) -> dict:
    """Turn a link (or, from scripts only, a local file) into plain text."""
    src = (src or "").strip()
    if allow_files:
        p = Path(os.path.expanduser(src))
        if p.exists():
            return {"kind": "file", "title": p.name, "url": str(p), "text": _read_file(p)[:MAX_CHARS * 2]}
    if not re.match(r"https?://", src, re.I):
        src = "https://" + src
    host = (urlparse(src).hostname or "").lower().removeprefix("www.")
    parts = [x for x in urlparse(src).path.split("/") if x]
    if host == "linkedin.com" or host.endswith(".linkedin.com"):
        return {
            "kind": "linkedin", "title": "LinkedIn", "url": src, "text": "",
            "needs_upload": True,
            "message": "LinkedIn blocks automated reading and its terms forbid it. On your profile choose "
                       "More → Save to PDF (or Settings → Data privacy → Get a copy of your data), then "
                       "upload that file as a LinkedIn source. For a LinkedIn job, copy the description and paste it.",
        }
    with httpx.Client(timeout=25, follow_redirects=False, trust_env=False,
                      headers={"User-Agent": UA, "Accept-Encoding": "gzip, deflate", "Accept": "text/html,application/pdf;q=0.9,*/*;q=0.5"}) as c:
        if host == "github.com" and parts and all(re.fullmatch(r"[A-Za-z0-9_.-]+", p) for p in parts[:2]):
            try:
                out = _github(parts, c)
            except httpx.HTTPStatusError as e:
                raise FetchError("GitHub couldn't find that profile or repository, or it's private"
                                 if e.response.status_code == 404 else "GitHub's rate limit was hit; try again in an hour") from e
            except httpx.HTTPError as e:
                raise FetchError("Couldn't reach GitHub") from e
            out["url"] = src
            return out
        try:
            r = _get(c, src)
        except httpx.HTTPError as e:
            raise FetchError(f"Couldn't open that link ({e.__class__.__name__})") from e
        ctype = r.headers.get("content-type", "")
        if "pdf" in ctype or src.lower().endswith(".pdf"):
            import io

            import pdfplumber

            with pdfplumber.open(io.BytesIO(r.content)) as pdf:
                text = "\n".join(pg.extract_text() or "" for pg in pdf.pages)
            return {"kind": "pdf", "title": parts[-1] if parts else host, "url": src, "text": text}
        if "html" not in ctype and "text" not in ctype:
            raise FetchError("That link isn't a web page or PDF")
        title, text = _html_to_text(r.text)
    if len(text) < 300:
        return {"kind": "web", "title": title, "url": src, "text": text, "thin": True,
                "message": "This page loads its content with JavaScript or needs sign-in. "
                           "Copy the text and paste it instead."}
    return {"kind": "web", "title": title, "url": src, "text": text}


# ---------------------------------------------------------------- tasks
JOB_SYS = (
    "You extract job postings into JSON. Use only facts stated in the text; use \"\" or [] when absent. "
    "Keys: title, company, location, work_mode (onsite|hybrid|remote|\"\"), employment_type, "
    "salary, seniority, required_skills[], preferred_skills[], responsibilities[], "
    "qualifications[], certifications[], education, clearance, apply_url, "
    "deadline (application closing date as YYYY-MM-DD, only if the text states one)."
)


def extract_job(text: str) -> dict:
    return _chat(JOB_SYS, text[:MAX_CHARS])


PROFILE_SYS = (
    "You read a person's portfolio, GitHub, website or profile and list what it shows about them, as JSON. "
    "Only include things the text supports; never guess. Keys: headline, skills[] (tools, languages, "
    "methods), projects[] ({name, summary, skills[], link}), roles[] ({title, org, dates, highlights[]}), "
    "certifications[], education[], links[]."
)


def extract_profile(text: str, kind: str = "web") -> dict:
    return _chat(PROFILE_SYS, f"Source type: {kind}\n\n{text[:MAX_CHARS]}")


FIX_SYS = (
    "You are a resume editor. Suggest at most 8 concrete fixes as JSON {\"fixes\": [{\"section\", "
    "\"original\", \"suggested\", \"why\"}]}. \"original\" must be copied exactly from the resume. "
    "Rewrite for strong action verbs, clarity, concision, ATS-friendly wording and, if a job posting "
    "is given, the posting's terminology. HARD RULE: do not add any number, metric, employer, title, "
    "date, tool or skill that is not already in the resume. Use the job posting only to choose which lines to "
    "improve and to prefer synonyms the resume already uses; never copy a technical term from the posting into a line "
    "unless that exact term already appears in the resume. If a bullet would benefit from a metric "
    "the resume lacks, keep the text truthful and say in \"why\" that the user could add one."
)

_STOP = set("a an and the of to in for with on at by from as or is are was were be been this that "
            "their its into over using use used via per across within while led built work".split())


def _tokens(s: str) -> set[str]:
    return {w.rstrip(".") for w in re.findall(r"[a-z0-9][a-z0-9+#.\-]*", s.lower()) if w not in _STOP}


def _grounded(suggested: str, resume: str, job: str) -> tuple[bool, str]:
    """A fix may only use numbers from the resume, and new capitalised/technical terms from
    the resume or the posting's *wording*, never a skill claim the resume can't back."""
    res_nums = set(re.findall(r"\d[\d,.]*%?", resume))
    for n in re.findall(r"\d[\d,.]*%?", suggested):
        if n not in res_nums:
            return False, f"adds the number {n}, which isn't in your resume"
    res_tok = _tokens(resume)
    # a capitalised word that opens a bullet or sentence is just grammar (e.g. "Maintained")
    body = re.sub(r"(^|[.!?:;]\s+|^\s*[-•*]\s*)([A-Z][a-z]+)", r"\1", suggested, flags=re.M)
    for term in re.findall(r"\b(?:[A-Z][A-Za-z0-9+#.]{1,}|[A-Z]{2,})\b", body):
        t = term.lower().strip(".")
        if t not in res_tok and t not in _STOP and len(t) > 2:
            return False, f"mentions \"{term}\", which your resume doesn't show"
    return True, ""


def suggest_resume_fixes(resume: str, job_text: str | None = None, evidence: str = "") -> dict:
    """`evidence` (the verified vault) widens what counts as already-true; the
    model only ever sees and edits `resume`."""
    user = f"RESUME:\n{resume[:MAX_CHARS // 2]}"
    if job_text:
        user += f"\n\nJOB POSTING:\n{job_text[:MAX_CHARS // 2]}"
    out = _chat(FIX_SYS, user)
    kept, dropped = [], []
    for f in out.get("fixes", []) if isinstance(out, dict) else []:
        orig, sug = (f.get("original") or "").strip(), (f.get("suggested") or "").strip()
        if not orig or not sug or orig == sug:
            continue
        if orig not in resume:
            dropped.append({**f, "reason": "original text not found in resume"})
            continue
        ok, why = _grounded(sug, resume + "\n" + evidence, job_text or "")
        (kept if ok else dropped).append(f if ok else {**f, "reason": why})
    return {"fixes": kept, "dropped": dropped}


PATH_SYS = (
    "You are a career coach. From the person's real skills and experience, suggest 5 career paths as "
    "JSON {\"paths\": [{\"title\", \"why_fit\", \"evidence\"[], \"gaps\"[], \"next_steps\"[], "
    "\"example_roles\"[], \"adjacent\": bool}]}. Include at least 2 adjacent or non-obvious paths the "
    "person might not search for (different industry, function or hybrid role) where their skills "
    "transfer. \"evidence\" must quote or closely paraphrase lines from the profile. \"gaps\" are "
    "honest missing skills/credentials. \"next_steps\" are concrete, free or low-cost where possible."
)


def suggest_career_paths(profile_text: str, extra_context: str = "") -> dict:
    user = f"PROFILE:\n{profile_text[:MAX_CHARS]}"
    if extra_context:
        user += f"\n\nPREFERENCES / NOTES:\n{extra_context[:1500]}"
    return _chat(PATH_SYS, user, timeout=400)
