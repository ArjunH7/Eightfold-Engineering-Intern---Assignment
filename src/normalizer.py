"""
normalizer.py — Normalize raw candidate records into a consistent format.

Responsibilities:
  * Convert phone numbers to E.164 format (via ``phonenumbers`` library).
  * Normalize dates to ``YYYY-MM`` format.
  * Canonicalize skill names using the mapping in ``utils.py``.
  * Trim whitespace from all string fields.
  * Deduplicate emails, phones, and skills.
  * Parse raw location strings into {city, region, country} objects.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from src.utils import canonicalize_skill, logger, parse_location_string


# ---------------------------------------------------------------------------
# Phone normalisation
# ---------------------------------------------------------------------------

def normalize_phone(raw: str, default_region: str = "US") -> Optional[str]:
    """Attempt to convert a raw phone string to E.164 format.

    Returns the E.164 string (e.g. ``"+15551234567"``) or *None* if the
    input is unparseable.
    """
    if not raw or not raw.strip():
        return None

    try:
        import phonenumbers
        parsed = phonenumbers.parse(raw.strip(), default_region)
        if phonenumbers.is_possible_number(parsed):
            return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
        else:
            logger.debug("Invalid phone number (phonenumbers): %s", raw)
            return None
    except ImportError:
        # Fallback: basic cleanup if phonenumbers not installed
        cleaned = re.sub(r"[^\d+]", "", raw.strip())
        if len(cleaned) >= 10:
            if not cleaned.startswith("+"):
                cleaned = "+1" + cleaned  # Assume US
            return cleaned
        return None
    except Exception:
        logger.debug("Phone parse error for: %s", raw)
        return None


# ---------------------------------------------------------------------------
# Date normalisation
# ---------------------------------------------------------------------------

def normalize_date(raw: str) -> Optional[str]:
    """Normalise a date string to ``YYYY-MM`` format.

    Handles common input patterns:
    - ``2020-01``, ``2020/01`` → ``2020-01``
    - ``Jan 2020``, ``January 2020`` → ``2020-01``
    - ``2020`` → ``2020-01`` (assume January)
    - ``Present`` / ``current`` → ``None``
    """
    if not raw or not raw.strip():
        return None

    raw = raw.strip()

    if raw.lower() in ("present", "current", "now"):
        return None

    # Already in YYYY-MM
    m = re.match(r"^(\d{4})[\-/](\d{1,2})$", raw)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}"

    # Month Year (e.g. "Jan 2020" or "January 2020")
    month_map = {
        "jan": "01", "january": "01",
        "feb": "02", "february": "02",
        "mar": "03", "march": "03",
        "apr": "04", "april": "04",
        "may": "05",
        "jun": "06", "june": "06",
        "jul": "07", "july": "07",
        "aug": "08", "august": "08",
        "sep": "09", "september": "09",
        "oct": "10", "october": "10",
        "nov": "11", "november": "11",
        "dec": "12", "december": "12",
    }
    m = re.match(r"^([A-Za-z]+)\s+(\d{4})$", raw)
    if m:
        month_key = m.group(1).lower()
        if month_key in month_map:
            return f"{m.group(2)}-{month_map[month_key]}"

    # Just a year
    m = re.match(r"^(\d{4})$", raw)
    if m:
        return f"{m.group(1)}-01"

    logger.debug("Could not normalise date: %s", raw)
    return raw  # Return as-is rather than dropping


# ---------------------------------------------------------------------------
# Normalise a full candidate record
# ---------------------------------------------------------------------------

def normalize_candidate(candidate: Dict[str, Any]) -> Dict[str, Any]:
    """Apply all normalisation rules to a single raw candidate dict.

    Mutates and returns the same dict for convenience.
    """
    # --- Trim whitespace from string fields ---
    for key in ("full_name", "headline", "current_company", "_source"):
        val = candidate.get(key)
        if isinstance(val, str):
            val = val.strip()
            if key == "full_name":
                val = val.title()
            candidate[key] = val

    # --- Normalise emails (lower-case, deduplicate) ---
    raw_emails: List[str] = candidate.get("emails", [])
    seen_emails: set = set()
    emails: List[str] = []
    for e in raw_emails:
        e_clean = e.strip().lower()
        if e_clean and e_clean not in seen_emails:
            seen_emails.add(e_clean)
            emails.append(e_clean)
    candidate["emails"] = emails

    # --- Normalise phones (E.164, deduplicate) ---
    raw_phones: List[str] = candidate.get("phones", [])
    seen_phones: set = set()
    phones: List[str] = []
    for p in raw_phones:
        normalized = normalize_phone(p)
        if normalized and normalized not in seen_phones:
            seen_phones.add(normalized)
            phones.append(normalized)
    candidate["phones"] = phones

    # --- Canonicalize skills (deduplicate) ---
    raw_skills: List[str] = candidate.get("skills_raw", [])
    seen_skills: set = set()
    skills: List[str] = []
    for s in raw_skills:
        canonical = canonicalize_skill(s)
        canonical_lower = canonical.lower()
        if canonical_lower not in seen_skills:
            seen_skills.add(canonical_lower)
            skills.append(canonical)
    candidate["skills"] = skills

    # --- Parse location ---
    location_raw = candidate.get("location_raw")
    if location_raw:
        candidate["location"] = parse_location_string(location_raw)
    else:
        candidate["location"] = {"city": None, "region": None, "country": None}

    # --- Normalise dates in experience & education ---
    for exp in candidate.get("experience", []):
        if exp.get("start"):
            exp["start"] = normalize_date(exp["start"])
        if exp.get("end"):
            exp["end"] = normalize_date(exp["end"])

    for edu in candidate.get("education", []):
        if edu.get("end_year"):
            try:
                edu["end_year"] = int(edu["end_year"])
            except (ValueError, TypeError):
                pass

    return candidate


def normalize_all(candidates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Normalise every candidate in the list."""
    for c in candidates:
        normalize_candidate(c)
    logger.info("Normalised %d candidate records", len(candidates))
    return candidates
