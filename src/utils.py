"""
utils.py — Shared utilities for the candidate data transformer.

Provides constants, type definitions, helper functions, and the skill
canonicalization map used across all pipeline stages.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from typing import Any, Dict, List, Optional

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
logger = logging.getLogger("transformer")

# ---------------------------------------------------------------------------
# Source priority — higher value wins during merge conflict resolution.
# Resume is the most authoritative; GitHub the least.
# ---------------------------------------------------------------------------
SOURCE_PRIORITY: Dict[str, int] = {
    "resume": 3,
    "recruiter_csv": 2,
    "github": 1,
}

# ---------------------------------------------------------------------------
# Source reliability weights — used to compute confidence scores.
# ---------------------------------------------------------------------------
SOURCE_RELIABILITY: Dict[str, float] = {
    "resume": 1.0,
    "recruiter_csv": 0.8,
    "github": 0.6,
}

# ---------------------------------------------------------------------------
# Canonical skill name mapping — normalises common aliases.
# ---------------------------------------------------------------------------
SKILL_CANONICAL_MAP: Dict[str, str] = {
    # Python ecosystem
    "python": "Python",
    "python3": "Python",
    "py": "Python",
    "pytorch": "PyTorch",
    "tensorflow": "TensorFlow",
    "tf": "TensorFlow",
    "scikit-learn": "Scikit-Learn",
    "sklearn": "Scikit-Learn",
    "pandas": "Pandas",
    "numpy": "NumPy",
    "flask": "Flask",
    "django": "Django",
    "fastapi": "FastAPI",

    # Machine learning
    "ml": "Machine Learning",
    "machine learning": "Machine Learning",
    "deep learning": "Deep Learning",
    "dl": "Deep Learning",
    "nlp": "Natural Language Processing",
    "natural language processing": "Natural Language Processing",
    "computer vision": "Computer Vision",
    "cv": "Computer Vision",
    "data science": "Data Science",
    "data analysis": "Data Analysis",

    # Cloud & infra
    "aws": "AWS",
    "amazon web services": "AWS",
    "gcp": "Google Cloud Platform",
    "google cloud": "Google Cloud Platform",
    "azure": "Microsoft Azure",
    "docker": "Docker",
    "kubernetes": "Kubernetes",
    "k8s": "Kubernetes",
    "terraform": "Terraform",
    "ci/cd": "CI/CD",
    "ci cd": "CI/CD",

    # Languages
    "javascript": "JavaScript",
    "js": "JavaScript",
    "typescript": "TypeScript",
    "ts": "TypeScript",
    "java": "Java",
    "c++": "C++",
    "cpp": "C++",
    "c#": "C#",
    "csharp": "C#",
    "golang": "Go",
    "go": "Go",
    "rust": "Rust",
    "ruby": "Ruby",
    "r": "R",
    "sql": "SQL",
    "nosql": "NoSQL",
    "shell": "Shell",
    "bash": "Shell",
    "html": "HTML",
    "css": "CSS",

    # Web
    "react": "React",
    "reactjs": "React",
    "react.js": "React",
    "angular": "Angular",
    "vue": "Vue.js",
    "vuejs": "Vue.js",
    "vue.js": "Vue.js",
    "node": "Node.js",
    "nodejs": "Node.js",
    "node.js": "Node.js",
    "nextjs": "Next.js",
    "next.js": "Next.js",
    "express": "Express.js",
    "expressjs": "Express.js",

    # Data
    "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "mysql": "MySQL",
    "mongodb": "MongoDB",
    "mongo": "MongoDB",
    "redis": "Redis",
    "elasticsearch": "Elasticsearch",
    "apache kafka": "Apache Kafka",
    "kafka": "Apache Kafka",

    # Other
    "rest": "REST APIs",
    "rest apis": "REST APIs",
    "restful": "REST APIs",
    "graphql": "GraphQL",
    "git": "Git",
    "github": "GitHub",
    "gitlab": "GitLab",
    "agile": "Agile",
    "scrum": "Scrum",
    "microservices": "Microservices",
    "distributed systems": "Distributed Systems",
    "leadership": "Leadership",
    "spring boot": "Spring Boot",
    "spring": "Spring",
}


def canonicalize_skill(skill: str) -> str:
    """Return the canonical form of a skill name.

    Performs case-insensitive lookup in the canonical map. If no mapping
    exists, returns the skill with title-case applied and leading/trailing
    whitespace stripped.
    """
    key = skill.strip().lower()
    return SKILL_CANONICAL_MAP.get(key, skill.strip().title())


def generate_candidate_id(*identifiers: str) -> str:
    """Deterministically generate a candidate_id from one or more identifiers.

    Uses SHA-256 truncated to 12 hex chars, prefixed with ``cand_``.
    Identifiers are lowered and sorted to guarantee the same id regardless
    of input order.
    """
    normalized = sorted(i.strip().lower() for i in identifiers if i)
    digest = hashlib.sha256("|".join(normalized).encode("utf-8")).hexdigest()[:12]
    return f"cand_{digest}"


def safe_read_json(path: str) -> Optional[Any]:
    """Read and parse a JSON file, returning *None* on any error."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError, OSError) as exc:
        logger.warning("Could not read JSON file %s: %s", path, exc)
        return None


def safe_read_text(path: str) -> Optional[str]:
    """Read a text file, returning *None* on any error."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read()
    except (FileNotFoundError, OSError) as exc:
        logger.warning("Could not read text file %s: %s", path, exc)
        return None


def ensure_dir(path: str) -> None:
    """Create directory (and parents) if it does not exist."""
    os.makedirs(path, exist_ok=True)


def parse_location_string(raw: str) -> Dict[str, Optional[str]]:
    """Best-effort parse of a free-text location into {city, region, country}.

    Handles common formats:
    - "San Francisco, CA"
    - "London, UK"
    - "Austin, TX, US"
    """
    if not raw or not raw.strip():
        return {"city": None, "region": None, "country": None}

    parts = [p.strip() for p in raw.split(",")]

    # US state abbreviations → country = "US"
    us_states = {
        "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA",
        "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD",
        "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ",
        "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC",
        "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY",
        "DC",
        # Also accept full spelled out for California / New York etc.
        "CALIFORNIA", "NEW YORK",
    }

    # Known ISO-3166 alpha-2 country codes (common ones)
    country_codes = {
        "US", "UK", "GB", "CA", "AU", "IN", "DE", "FR", "JP", "CN",
        "BR", "MX", "KR", "IT", "ES", "NL", "SE", "NO", "DK", "FI",
        "SG", "NZ", "IE", "IL", "CH", "AT", "BE", "PT",
    }

    city: Optional[str] = None
    region: Optional[str] = None
    country: Optional[str] = None

    if len(parts) == 1:
        city = parts[0]
    elif len(parts) == 2:
        city = parts[0]
        second = parts[1].upper()
        # Check US states FIRST (CA = California, not Canada)
        if second in us_states:
            region = parts[1]
            country = "US"
        elif second in country_codes:
            country = "GB" if second == "UK" else second
        elif len(second) == 2:
            region = parts[1]
            country = "US"
        else:
            region = parts[1]
    elif len(parts) >= 3:
        city = parts[0]
        region = parts[1]
        third = parts[2].upper()
        country = "GB" if third == "UK" else third

    return {"city": city, "region": region, "country": country}
