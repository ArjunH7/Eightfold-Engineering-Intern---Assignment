"""
extractor.py — Extract candidate records from diverse input sources.

Each extractor returns a list of *raw* candidate dicts with a ``_source``
meta-field (e.g. ``"recruiter_csv"``, ``"github"``, ``"resume"``).
Down-stream stages (normalizer, merger) rely on ``_source`` for priority
and provenance tracking.

Supported sources:
  * Recruiter CSV  — structured rows with name, email, phone, etc.
  * GitHub JSON    — public profile + repos array (language → skills).
  * Resume text    — plain-text (or PDF-extracted) résumé with regex parsing.
"""

from __future__ import annotations

import csv
import io
import re
from typing import Any, Dict, List, Optional

from src.utils import logger, parse_location_string, safe_read_json, safe_read_text

# ---------------------------------------------------------------------------
# Recruiter CSV extractor
# ---------------------------------------------------------------------------

def extract_recruiter_csv(path: str) -> List[Dict[str, Any]]:
    """Parse a recruiter CSV file into a list of raw candidate dicts.

    Expected columns (case-insensitive, flexible naming):
        name, email, phone, current_company, title, location, skills, linkedin

    Rows where *both* name and email are missing are silently skipped.
    """
    text = safe_read_text(path)
    if text is None:
        logger.warning("Recruiter CSV not found or unreadable: %s", path)
        return []

    candidates: List[Dict[str, Any]] = []
    reader = csv.DictReader(io.StringIO(text))

    for row in reader:
        # Normalise header keys to lower-case, strip whitespace
        row = {k.strip().lower(): (v.strip() if v else "") for k, v in row.items()}

        name = row.get("name", "")
        email = row.get("email", "")

        # Skip empty / garbage rows
        if not name and not email:
            logger.debug("Skipping CSV row with no name and no email")
            continue

        skills_raw = row.get("skills", "")
        skills = [s.strip() for s in skills_raw.split(",") if s.strip()] if skills_raw else []

        candidate: Dict[str, Any] = {
            "_source": "recruiter_csv",
            "full_name": name or None,
            "emails": [email] if email else [],
            "phones": [row.get("phone", "")] if row.get("phone") else [],
            "location_raw": row.get("location", "") or None,
            "headline": row.get("title", "") or None,
            "current_company": row.get("current_company", "") or None,
            "skills_raw": skills,
            "links": {},
        }

        linkedin = row.get("linkedin", "")
        if linkedin:
            candidate["links"]["linkedin"] = linkedin

        candidates.append(candidate)

    logger.info("Extracted %d candidates from recruiter CSV", len(candidates))
    return candidates


# ---------------------------------------------------------------------------
# GitHub JSON extractor
# ---------------------------------------------------------------------------

def extract_github_json(path: str) -> List[Dict[str, Any]]:
    """Parse a GitHub profiles JSON file into raw candidate dicts.

    The JSON should be an array of objects, each representing a GitHub user
    profile with an optional ``repos`` array.  Repo *languages* are treated
    as inferred skills.
    """
    data = safe_read_json(path)
    if data is None:
        return []
    if not isinstance(data, list):
        data = [data]

    candidates: List[Dict[str, Any]] = []

    for profile in data:
        if not isinstance(profile, dict):
            continue

        name = profile.get("name", "") or ""
        email = profile.get("email", "") or ""
        login = profile.get("login", "") or ""

        if not name and not email and not login:
            continue

        # Extract languages from repos as skills
        skills: List[str] = []
        for repo in profile.get("repos", []):
            lang = repo.get("language")
            if lang and lang not in skills:
                skills.append(lang)

        links: Dict[str, Any] = {}
        html_url = profile.get("html_url", "")
        if html_url:
            links["github"] = html_url
        blog = profile.get("blog", "")
        if blog:
            links["portfolio"] = blog

        bio = profile.get("bio", "") or None

        candidate: Dict[str, Any] = {
            "_source": "github",
            "full_name": name or None,
            "emails": [email] if email else [],
            "phones": [],
            "location_raw": profile.get("location", "") or None,
            "headline": bio,
            "skills_raw": skills,
            "links": links,
            "github_login": login,
            "github_repos": profile.get("public_repos"),
            "github_followers": profile.get("followers"),
        }

        candidates.append(candidate)

    logger.info("Extracted %d candidates from GitHub JSON", len(candidates))
    return candidates


# ---------------------------------------------------------------------------
# Resume text extractor
# ---------------------------------------------------------------------------

def extract_resume_text(path: str) -> List[Dict[str, Any]]:
    """Extract candidate information from a plain-text résumé.

    Also attempts to parse PDF files using PyPDF2 if the path ends in
    ``.pdf``.  Falls back gracefully if PyPDF2 is unavailable or the file
    cannot be parsed.

    Uses regex-based heuristics to locate:
    - Name (first non-blank line or ``RESUME — <name>`` header)
    - Emails
    - Phone numbers
    - LinkedIn / GitHub / portfolio URLs
    - Skills section
    - Experience blocks
    - Education blocks
    - Headline
    """
    text: Optional[str] = None

    if path.lower().endswith(".pdf"):
        text = _extract_pdf_text(path)
    else:
        text = safe_read_text(path)

    if not text:
        logger.warning("Resume file not found or empty: %s", path)
        return []

    candidate = _parse_resume_text(text)
    if candidate:
        logger.info("Extracted 1 candidate from resume: %s", path)
        return [candidate]
    return []


def _extract_pdf_text(path: str) -> Optional[str]:
    """Attempt to extract text from a PDF file using PyPDF2."""
    try:
        from PyPDF2 import PdfReader  # type: ignore[import-untyped]
        reader = PdfReader(path)
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n".join(pages)
    except ImportError:
        logger.warning("PyPDF2 not installed — cannot parse PDF: %s", path)
        return None
    except Exception as exc:
        logger.warning("Failed to parse PDF %s: %s", path, exc)
        return None


def _parse_resume_text(text: str) -> Optional[Dict[str, Any]]:
    """Regex-based extraction from plain-text résumé content."""
    lines = text.strip().split("\n")
    if not lines:
        return None

    # --- Emails ---
    emails = list(set(re.findall(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", text)))

    # --- Phones ---
    phone_pattern = r"[\+]?[\d\s\(\)\-\.]{7,20}"
    phones_raw = re.findall(phone_pattern, text)
    phones = []
    for p in phones_raw:
        cleaned = re.sub(r"[^\d+]", "", p)
        if len(cleaned) >= 7:
            phones.append(p.strip())
    # Deduplicate while preserving order
    seen_phones: set = set()
    unique_phones: List[str] = []
    for p in phones:
        cleaned = re.sub(r"[^\d+]", "", p)
        if cleaned not in seen_phones:
            seen_phones.add(cleaned)
            unique_phones.append(p)
    phones = unique_phones

    # --- Name ---
    name = None
    # Try "RESUME — Name" pattern first
    name_match = re.search(r"RESUME\s*[—–\-]\s*(.+)", lines[0], re.IGNORECASE)
    if name_match:
        name = name_match.group(1).strip()
    else:
        # Use first non-empty line that doesn't look like a section header or email
        for line in lines:
            line = line.strip()
            if line and not re.match(r"^(RESUME|EXPERIENCE|EDUCATION|SKILLS|HEADLINE|SUMMARY)", line, re.IGNORECASE):
                if "@" not in line and not re.match(phone_pattern, line):
                    name = line
                    break

    # --- Links ---
    links: Dict[str, Any] = {}
    other_links: List[str] = []
    url_pattern = r"https?://[^\s,|]+"
    for url in re.findall(url_pattern, text):
        url_lower = url.lower()
        if "linkedin.com" in url_lower:
            links["linkedin"] = url
        elif "github.com" in url_lower:
            links["github"] = url
        else:
            other_links.append(url)
            
    # Deduplicate other links
    existing_urls = set(links.values())
    unique_other = []
    for url in other_links:
        if url not in existing_urls and url not in unique_other:
            unique_other.append(url)
            
    if unique_other:
        links["other"] = unique_other

    # --- Headline ---
    headline = None
    headline_match = re.search(r"(?:HEADLINE|SUMMARY)\s*\n(.+?)(?:\n\n|\nEXPERIENCE|\nEDUCATION|\nSKILLS)", text, re.IGNORECASE | re.DOTALL)
    if headline_match:
        headline = headline_match.group(1).strip()

    # --- Skills ---
    skills: List[str] = []
    skills_match = re.search(r"SKILLS\s*\n(.+?)(?:\n\n|\Z)", text, re.IGNORECASE | re.DOTALL)
    if skills_match:
        skills_text = skills_match.group(1).strip()
        skills = [s.strip() for s in re.split(r"[,\n•·\-]", skills_text) if s.strip()]

    # --- Experience ---
    experience: List[Dict[str, Any]] = []
    exp_match = re.search(r"EXPERIENCE\s*\n(.+?)(?:\nEDUCATION|\nSKILLS|\Z)", text, re.IGNORECASE | re.DOTALL)
    if exp_match:
        exp_text = exp_match.group(1).strip()
        # Match patterns like "Title — Company" or "Title at Company"
        exp_blocks = re.split(r"\n(?=[A-Z][a-zA-Z\s]+[—–\-@])", exp_text)
        for block in exp_blocks:
            block = block.strip()
            if not block:
                continue
            # Parse title and company
            header_match = re.match(r"(.+?)\s*[—–\-]+\s*(.+)", block.split("\n")[0])
            if header_match:
                title = header_match.group(1).strip()
                company = header_match.group(2).strip()
            else:
                title = block.split("\n")[0].strip()
                company = None

            # Parse date range
            date_match = re.search(r"(\d{4}[\-/]\d{2})\s*(?:to|–|—|-)\s*(\d{4}[\-/]\d{2}|[Pp]resent)", block)
            start_date = date_match.group(1) if date_match else None
            end_raw = date_match.group(2) if date_match else None
            end_date = None if (end_raw and end_raw.lower() == "present") else end_raw

            # Summary: bullet points
            bullet_lines = [l.strip().lstrip("-•· ") for l in block.split("\n")[1:] if l.strip().startswith(("-", "•", "·"))]
            summary = "; ".join(bullet_lines) if bullet_lines else None

            experience.append({
                "company": company,
                "title": title,
                "start": start_date,
                "end": end_date,
                "summary": summary,
            })

    # --- Education ---
    education: List[Dict[str, Any]] = []
    edu_match = re.search(r"EDUCATION\s*\n(.+?)(?:\nSKILLS|\nEXPERIENCE|\Z)", text, re.IGNORECASE | re.DOTALL)
    if edu_match:
        edu_text = edu_match.group(1).strip()
        edu_blocks = re.split(r"\n(?=[A-Z])", edu_text)
        for block in edu_blocks:
            block = block.strip()
            if not block:
                continue
            # Parse degree and institution
            header_match = re.match(r"(.+?)\s*[—–\-]+\s*(.+)", block.split("\n")[0])
            if header_match:
                degree = header_match.group(1).strip()
                institution = header_match.group(2).strip()
            else:
                degree = block.split("\n")[0].strip()
                institution = None

            # Parse years
            year_match = re.search(r"(\d{4})\s*(?:to|–|—|-)\s*(\d{4})", block)
            end_year = int(year_match.group(2)) if year_match else None

            # Extract field from degree
            field = None
            field_match = re.search(r"(?:in|of)\s+(.+?)$", degree)
            if field_match:
                field = field_match.group(1).strip()

            education.append({
                "institution": institution,
                "degree": degree,
                "field": field,
                "end_year": end_year,
            })

    # --- Years of experience ---
    years_experience = None
    yoe_match = re.search(r"(\d+)\+?\s*years?\s*(?:of\s+)?experience", text, re.IGNORECASE)
    if yoe_match:
        years_experience = int(yoe_match.group(1))
    elif experience:
        # Infer from experience blocks date range
        import datetime
        earliest = None
        for exp in experience:
            if exp.get("start"):
                try:
                    parts = exp["start"].split("-")
                    year = int(parts[0])
                    if earliest is None or year < earliest:
                        earliest = year
                except (ValueError, IndexError):
                    pass
        if earliest:
            years_experience = datetime.date.today().year - earliest

    # --- Location ---
    location_raw = None
    # Try to find location near the top (e.g. second line with city, state pattern)
    for line in lines[:5]:
        if re.search(r"\b[A-Z][a-z]+(?:,\s*[A-Z]{2})\b", line):
            # Extract the location portion
            loc_match = re.search(r"([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*,\s*[A-Z]{2,})", line)
            if loc_match:
                location_raw = loc_match.group(1)
                break

    candidate: Dict[str, Any] = {
        "_source": "resume",
        "full_name": name,
        "emails": emails,
        "phones": phones,
        "location_raw": location_raw,
        "headline": headline,
        "skills_raw": skills,
        "links": links,
        "experience": experience,
        "education": education,
        "years_experience": years_experience,
    }

    return candidate


# ---------------------------------------------------------------------------
# Unified extraction entry-point
# ---------------------------------------------------------------------------

def extract_all(input_dir: str) -> List[Dict[str, Any]]:
    """Run all extractors against the files in *input_dir*.

    Returns the flat, concatenated list of raw candidate dicts from every
    source that was found.
    """
    import os
    candidates: List[Dict[str, Any]] = []

    csv_path = os.path.join(input_dir, "recruiter.csv")
    if os.path.isfile(csv_path):
        candidates.extend(extract_recruiter_csv(csv_path))

    json_path = os.path.join(input_dir, "github.json")
    if os.path.isfile(json_path):
        candidates.extend(extract_github_json(json_path))

    # Support both .txt and .pdf résumés
    for ext in ("resume.txt", "resume.pdf"):
        resume_path = os.path.join(input_dir, ext)
        if os.path.isfile(resume_path):
            candidates.extend(extract_resume_text(resume_path))
            break  # Use the first one found

    logger.info("Total raw candidates extracted: %d", len(candidates))
    return candidates
