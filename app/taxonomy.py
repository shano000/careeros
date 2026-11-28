"""Skill taxonomy: canonical names, synonyms, acronym expansion, adjacency.

Deterministic and auditable — no LLM required for matching. Extend via
data files in production; this seed covers common tech/business skills.
"""
from __future__ import annotations

# canonical -> set of synonyms/acronyms (all lowercase)
SYNONYMS: dict[str, set[str]] = {
    "aws": {"amazon web services", "aws cloud"},
    "gcp": {"google cloud platform", "google cloud"},
    "azure": {"microsoft azure"},
    "ci/cd": {"continuous integration", "continuous deployment", "continuous delivery",
              "ci cd", "cicd", "ci-cd"},
    "machine learning": {"ml"},
    "deep learning": {"dl", "neural networks"},
    "natural language processing": {"nlp"},
    "artificial intelligence": {"ai"},
    "crm": {"customer relationship management"},
    "salesforce": {"sfdc", "salesforce.com"},
    "javascript": {"js", "ecmascript"},
    "typescript": {"ts"},
    "python": set(),
    "java": set(),
    "c++": {"cpp"},
    "c#": {"csharp", "c sharp"},
    "go": {"golang"},
    "ruby": {"ruby on rails", "rails"},
    "php": set(),
    "sql": {"structured query language"},
    "postgresql": {"postgres"},
    "mysql": set(),
    "mongodb": {"mongo"},
    "redis": set(),
    "elasticsearch": {"elastic search", "elk"},
    "kafka": {"apache kafka"},
    "spark": {"apache spark", "pyspark"},
    "hadoop": set(),
    "airflow": {"apache airflow"},
    "dbt": set(),
    "snowflake": set(),
    "bigquery": {"big query"},
    "tableau": set(),
    "power bi": {"powerbi"},
    "looker": set(),
    "excel": {"microsoft excel", "ms excel"},
    "react": {"react.js", "reactjs"},
    "angular": {"angularjs", "angular.js"},
    "vue": {"vue.js", "vuejs"},
    "next.js": {"nextjs"},
    "node.js": {"node", "nodejs"},
    "django": set(),
    "flask": set(),
    "fastapi": set(),
    "graphql": set(),
    "rest api": {"rest", "restful", "restful api", "rest apis"},
    "microservices": {"micro-services", "microservice architecture"},
    "docker": {"containerization", "containers"},
    "kubernetes": {"k8s"},
    "terraform": {"infrastructure as code", "iac"},
    "ansible": set(),
    "jenkins": set(),
    "git": {"github", "gitlab", "version control"},
    "linux": {"unix"},
    "agile": {"agile methodology", "agile development"},
    "scrum": set(),
    "kanban": set(),
    "jira": set(),
    "confluence": set(),
    "project management": {"program management"},
    "product management": {"product owner"},
    "stakeholder management": {"stakeholder engagement"},
    "data analysis": {"data analytics", "analytics"},
    "data engineering": {"data pipelines", "etl", "elt"},
    "data science": set(),
    "statistics": {"statistical analysis", "statistical modeling"},
    "a/b testing": {"ab testing", "experimentation", "split testing"},
    "pytorch": {"torch"},
    "tensorflow": {"tf"},
    "scikit-learn": {"sklearn", "scikit learn"},
    "pandas": set(),
    "numpy": set(),
    "computer vision": {"cv", "image processing"},
    "llm": {"large language models", "large language model", "llms",
            "generative ai", "genai"},
    "prompt engineering": set(),
    "rag": {"retrieval-augmented generation", "retrieval augmented generation"},
    "cybersecurity": {"information security", "infosec", "security engineering"},
    "penetration testing": {"pen testing", "pentest"},
    "soc 2": {"soc2"},
    "gdpr": {"general data protection regulation"},
    "hipaa": set(),
    "pci dss": {"pci-dss", "pci"},
    "sox": {"sarbanes-oxley", "sarbanes oxley"},
    "financial modeling": {"financial models"},
    "budgeting": {"budget management"},
    "forecasting": set(),
    "gaap": {"generally accepted accounting principles"},
    "seo": {"search engine optimization"},
    "sem": {"search engine marketing", "paid search"},
    "google analytics": {"ga4"},
    "content marketing": set(),
    "email marketing": set(),
    "hubspot": set(),
    "communication": {"communication skills", "written communication",
                      "verbal communication"},
    "leadership": {"team leadership", "people management", "people leadership"},
    "mentoring": {"mentorship", "coaching"},
    "cross-functional collaboration": {"cross functional", "cross-functional teams",
                                       "cross-functional"},
    "problem solving": {"problem-solving", "analytical skills"},
    "customer service": {"customer support", "client service"},
    "sales": {"business development", "bd"},
    "negotiation": set(),
    "public speaking": {"presentations", "presentation skills"},
    "ux design": {"user experience", "ux"},
    "ui design": {"user interface", "ui"},
    "figma": set(),
    "accessibility": {"a11y", "wcag"},
    "devops": set(),
    "sre": {"site reliability engineering", "site reliability"},
    "observability": {"monitoring", "datadog", "grafana", "prometheus"},
    "pmp": {"project management professional"},
    "cpa": {"certified public accountant"},
    "cfa": {"chartered financial analyst"},
    "cissp": set(),
    "aws certified": {"aws certification"},
    "six sigma": {"lean six sigma"},
    "itil": set(),
}

# adjacency for transferable-skill analysis: skill -> related skills
ADJACENT: dict[str, set[str]] = {
    "gcp": {"aws", "azure"},
    "aws": {"gcp", "azure"},
    "azure": {"aws", "gcp"},
    "postgresql": {"mysql", "sql"},
    "mysql": {"postgresql", "sql"},
    "react": {"angular", "vue", "javascript"},
    "angular": {"react", "vue"},
    "vue": {"react", "angular"},
    "pytorch": {"tensorflow", "machine learning"},
    "tensorflow": {"pytorch", "machine learning"},
    "scrum": {"agile", "kanban"},
    "kanban": {"agile", "scrum"},
    "power bi": {"tableau", "looker"},
    "tableau": {"power bi", "looker"},
    "looker": {"tableau", "power bi"},
    "docker": {"kubernetes"},
    "kubernetes": {"docker", "terraform"},
    "django": {"flask", "fastapi", "python"},
    "flask": {"django", "fastapi", "python"},
    "fastapi": {"django", "flask", "python"},
    "go": {"python", "java"},
    "kafka": {"redis", "spark"},
    "snowflake": {"bigquery", "sql"},
    "bigquery": {"snowflake", "sql"},
}

SOFT_SKILLS = {
    "communication", "leadership", "mentoring", "problem solving",
    "cross-functional collaboration", "negotiation", "public speaking",
    "customer service", "stakeholder management",
}

CERT_TERMS = {"pmp", "cpa", "cfa", "cissp", "aws certified", "six sigma", "itil",
              "soc 2"}

_TERM_TO_CANON: dict[str, str] = {}
for canon, syns in SYNONYMS.items():
    _TERM_TO_CANON[canon] = canon
    for s in syns:
        _TERM_TO_CANON[s] = canon

ALL_TERMS = sorted(_TERM_TO_CANON.keys(), key=len, reverse=True)


# display casing for canonical (lowercase) skill names
_DISPLAY = {
    "ci/cd": "CI/CD", "rest api": "REST APIs", "aws": "AWS", "gcp": "GCP",
    "sql": "SQL", "llm": "LLMs", "nlp": "NLP", "seo": "SEO", "sem": "SEM",
    "crm": "CRM", "sre": "SRE", "rag": "RAG", "php": "PHP", "dbt": "dbt",
    "ui design": "UI Design", "ux design": "UX Design", "itil": "ITIL",
    "pmp": "PMP", "cpa": "CPA", "cfa": "CFA", "cissp": "CISSP",
    "gdpr": "GDPR", "hipaa": "HIPAA", "pci dss": "PCI DSS", "sox": "SOX",
    "soc 2": "SOC 2", "a/b testing": "A/B Testing", "power bi": "Power BI",
    "node.js": "Node.js", "next.js": "Next.js", "javascript": "JavaScript",
    "typescript": "TypeScript", "postgresql": "PostgreSQL",
    "mysql": "MySQL", "mongodb": "MongoDB", "graphql": "GraphQL",
    "devops": "DevOps", "pytorch": "PyTorch", "tensorflow": "TensorFlow",
    "numpy": "NumPy", "fastapi": "FastAPI", "github": "GitHub",
    "linkedin": "LinkedIn", "bigquery": "BigQuery", "hubspot": "HubSpot",
}


def display_name(canon: str) -> str:
    """Human/recruiter-facing casing for a canonical skill name."""
    return _DISPLAY.get(canon, canon.title() if canon.islower() else canon)


def canonicalize(term: str) -> str | None:
    """Map a surface term to its canonical skill, or None if unknown."""
    return _TERM_TO_CANON.get(term.lower().strip())


def synonyms_of(canon: str) -> set[str]:
    return {canon} | SYNONYMS.get(canon, set())


def adjacent_skills(canon: str) -> set[str]:
    return ADJACENT.get(canon, set())
