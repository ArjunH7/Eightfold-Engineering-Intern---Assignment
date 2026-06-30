"""
validator.py — Validate merged candidate profiles before output.

Validation rules:
  * **Email** — must match RFC-5322-like regex pattern.
  * **Phone** — must be in E.164 format (``+`` followed by digits).
  * **Required fields** — ``full_name`` and at least one email are required.
  * **Graceful degradation** — invalid values are replaced with ``None``
    rather than raising exceptions. Validation warnings are logged.

The validator never crashes on bad input.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

from src.utils import logger

# RFC-5322 simplified email regex
EMAIL_REGEX = re.compile(
    r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$"
)

# E.164 phone regex
PHONE_E164_REGEX = re.compile(r"^\+[1-9]\d{1,14}$")


def validate_email(email: str) -> bool:
    """Return True if the email matches a valid pattern."""
    return bool(EMAIL_REGEX.match(email.strip()))


def validate_phone(phone: str) -> bool:
    """Return True if the phone is in valid E.164 format."""
    return bool(PHONE_E164_REGEX.match(phone.strip()))


def validate_profile(
    profile: Dict[str, Any],
) -> Tuple[Dict[str, Any], List[str]]:
    """Validate a merged candidate profile.

    Returns (cleaned_profile, list_of_warnings).

    Invalid emails/phones are removed. Missing required fields produce
    warnings but never exceptions.
    """
    warnings: List[str] = []
    cid = profile.get("candidate_id", "unknown")

    # --- Validate emails ---
    raw_emails = profile.get("emails", [])
    valid_emails: List[str] = []
    for email in raw_emails:
        if validate_email(email):
            valid_emails.append(email)
        else:
            warnings.append(f"[{cid}] Invalid email removed: {email}")
    profile["emails"] = valid_emails

    # --- Validate phones ---
    raw_phones = profile.get("phones", [])
    valid_phones: List[str] = []
    for phone in raw_phones:
        if validate_phone(phone):
            valid_phones.append(phone)
        else:
            warnings.append(f"[{cid}] Invalid phone removed: {phone}")
    profile["phones"] = valid_phones

    # --- Required fields ---
    if not profile.get("full_name"):
        warnings.append(f"[{cid}] Missing required field: full_name")
        profile["full_name"] = None

    if not profile.get("emails"):
        warnings.append(f"[{cid}] Missing required field: emails (no valid email)")

    # --- Ensure nullable fields default to None, not empty ---
    for field in ("headline", "years_experience"):
        if profile.get(field) == "":
            profile[field] = None

    # --- Ensure list fields are lists ---
    for field in ("emails", "phones", "skills", "experience", "education"):
        if not isinstance(profile.get(field), list):
            profile[field] = []

    # --- Ensure location is a dict ---
    if not isinstance(profile.get("location"), dict):
        profile["location"] = {"city": None, "region": None, "country": None}

    # --- Ensure links is a dict ---
    if not isinstance(profile.get("links"), dict):
        profile["links"] = {}

    return profile, warnings


def validate_all(
    profiles: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Validate all profiles. Returns (validated_profiles, all_warnings)."""
    all_warnings: List[str] = []
    validated: List[Dict[str, Any]] = []

    for profile in profiles:
        try:
            cleaned, warnings = validate_profile(profile)
            if not cleaned.get("full_name") and not cleaned.get("emails") and not cleaned.get("phones") and not cleaned.get("skills"):
                msg = f"[{cleaned.get('candidate_id', 'unknown')}] Dropped empty candidate with no identifying info"
                logger.warning(msg)
                all_warnings.append(msg)
                continue
            all_warnings.extend(warnings)
            validated.append(cleaned)
        except Exception as exc:
            # Never crash — log and skip
            cid = profile.get("candidate_id", "unknown")
            msg = f"[{cid}] Unexpected validation error: {exc}"
            logger.error(msg)
            all_warnings.append(msg)
            validated.append(profile)

    for w in all_warnings:
        logger.warning(w)

    logger.info(
        "Validated %d profiles with %d warnings",
        len(validated), len(all_warnings),
    )
    return validated, all_warnings
