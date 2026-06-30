"""
merger.py — Merge duplicate candidate records into unified profiles.

Merge strategy:
  1. **Matching** — Two records are considered the same candidate if they
     share at least one email address (after normalisation) OR if their
     ``full_name`` matches exactly (case-insensitive).
  2. **Conflict resolution** — When multiple sources provide conflicting
     values for a scalar field, the source with higher priority wins
     (Resume > Recruiter CSV > GitHub, per ``SOURCE_PRIORITY``).
  3. **List merging** — For list fields (emails, phones, skills), values
     are unioned across all sources with deduplication.
  4. **Provenance** — The winning source for each field is recorded in a
     ``source_map`` that feeds into the provenance module.
  5. **Confidence** — Computed from source reliability, field completeness,
     and cross-source corroboration.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple

from src.confidence import compute_overall_confidence, compute_skill_confidence
from src.provenance import build_provenance_list
from src.utils import SOURCE_PRIORITY, generate_candidate_id, logger


def _candidate_match_key(candidate: Dict[str, Any]) -> Tuple[Optional[str], Set[str]]:
    """Return (normalised name, set of emails) for matching."""
    name = (candidate.get("full_name") or "").strip().lower() or None
    emails = {e.lower() for e in candidate.get("emails", []) if e}
    return name, emails


def group_candidates(candidates: List[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    """Group raw candidate records that refer to the same person.

    Uses email overlap *or* exact name match as the matching criterion.
    Implements a simple union-find approach for transitive merges:
    if A shares email with B, and B shares name with C, all three merge.
    """
    n = len(candidates)
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    # Pre-compute keys
    keys = [_candidate_match_key(c) for c in candidates]

    # Build email → index map
    email_to_idx: Dict[str, int] = {}
    for i, (_, emails) in enumerate(keys):
        for email in emails:
            if email in email_to_idx:
                union(i, email_to_idx[email])
            else:
                email_to_idx[email] = i

    # Build name → index map (only for non-empty names)
    name_to_idx: Dict[str, int] = {}
    for i, (name, _) in enumerate(keys):
        if name:
            if name in name_to_idx:
                union(i, name_to_idx[name])
            else:
                name_to_idx[name] = i

    # Collect groups
    groups: Dict[int, List[int]] = {}
    for i in range(n):
        root = find(i)
        groups.setdefault(root, []).append(i)

    result = [[candidates[i] for i in group] for group in groups.values()]
    logger.info(
        "Grouped %d raw records into %d unique candidates",
        len(candidates), len(result),
    )
    return result


def _pick_by_priority(
    records: List[Dict[str, Any]],
    field: str,
) -> Tuple[Any, str]:
    """From a list of records, pick the value for *field* from the
    highest-priority source that has a non-empty value.

    Returns (value, winning_source).
    """
    best_val = None
    best_source = "unknown"
    best_priority = -1

    for rec in records:
        val = rec.get(field)
        source = rec.get("_source", "unknown")
        priority = SOURCE_PRIORITY.get(source, 0)

        if val is None:
            continue
        # Skip empty strings, empty lists, empty dicts
        if isinstance(val, str) and not val.strip():
            continue
        if isinstance(val, (list, dict)) and len(val) == 0:
            continue

        if priority > best_priority:
            best_priority = priority
            best_val = val
            best_source = source

    return best_val, best_source


def _merge_lists(
    records: List[Dict[str, Any]],
    field: str,
    dedup_key=None,
) -> Tuple[List, List[str]]:
    """Union list field values across all records, deduplicating.

    Returns (merged_list, list_of_contributing_sources).
    """
    merged: List = []
    sources: List[str] = []
    seen: set = set()

    # Sort records by priority (highest first) so higher-priority values
    # appear first in the merged list
    sorted_records = sorted(
        records,
        key=lambda r: SOURCE_PRIORITY.get(r.get("_source", ""), 0),
        reverse=True,
    )

    for rec in sorted_records:
        vals = rec.get(field, [])
        source = rec.get("_source", "unknown")
        if not isinstance(vals, list):
            continue
        for v in vals:
            key = dedup_key(v) if dedup_key else (v.lower() if isinstance(v, str) else v)
            if key not in seen:
                seen.add(key)
                merged.append(v)
                if source not in sources:
                    sources.append(source)

    return merged, sources


def _merge_dicts(
    records: List[Dict[str, Any]],
    field: str,
) -> Tuple[Dict, List[str]]:
    """Merge dict field values, with higher-priority sources overriding."""
    merged: Dict = {}
    sources: List[str] = []

    # Sort by priority ascending so higher-priority values overwrite
    sorted_records = sorted(
        records,
        key=lambda r: SOURCE_PRIORITY.get(r.get("_source", ""), 0),
    )

    for rec in sorted_records:
        val = rec.get(field)
        source = rec.get("_source", "unknown")
        if isinstance(val, dict) and val:
            merged.update(val)
            if source not in sources:
                sources.append(source)

    return merged, sources


def merge_group(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Merge a group of records for the same candidate into one profile.

    Returns the merged canonical profile with provenance and confidence.
    """
    source_map: Dict[str, Any] = {}  # field → source(s)
    contributing_sources: List[str] = list({
        r.get("_source", "unknown") for r in records
    })

    # --- Scalar fields (pick by priority) ---
    full_name, src = _pick_by_priority(records, "full_name")
    source_map["full_name"] = src

    headline, src = _pick_by_priority(records, "headline")
    source_map["headline"] = src

    location, src = _pick_by_priority(records, "location")
    source_map["location"] = src

    years_experience, src = _pick_by_priority(records, "years_experience")
    source_map["years_experience"] = src

    # --- List fields (union) ---
    emails, email_sources = _merge_lists(records, "emails")
    source_map["emails"] = email_sources

    phones, phone_sources = _merge_lists(records, "phones")
    source_map["phones"] = phone_sources

    # --- Skills (union with per-skill source tracking) ---
    skill_source_map: Dict[str, List[str]] = {}  # canonical skill → [sources]
    for rec in records:
        source = rec.get("_source", "unknown")
        for skill in rec.get("skills", []):
            skill_lower = skill.lower()
            if skill_lower not in skill_source_map:
                skill_source_map[skill_lower] = []
            if source not in skill_source_map[skill_lower]:
                skill_source_map[skill_lower].append(source)

    skills_with_confidence = []
    skill_names_seen: set = set()
    # Again sort by priority
    for rec in sorted(records, key=lambda r: SOURCE_PRIORITY.get(r.get("_source", ""), 0), reverse=True):
        for skill in rec.get("skills", []):
            skill_lower = skill.lower()
            if skill_lower not in skill_names_seen:
                skill_names_seen.add(skill_lower)
                sources_for_skill = skill_source_map.get(skill_lower, [])
                skills_with_confidence.append({
                    "name": skill,
                    "confidence": compute_skill_confidence(skill, sources_for_skill),
                    "sources": sources_for_skill,
                })
    source_map["skills"] = list({s for sources in skill_source_map.values() for s in sources})

    # --- Experience (pick from highest priority source that has it) ---
    experience, src = _pick_by_priority(records, "experience")
    if experience is None:
        experience = []
    source_map["experience"] = src

    # --- Education (pick from highest priority source that has it) ---
    education, src = _pick_by_priority(records, "education")
    if education is None:
        education = []
    source_map["education"] = src

    # --- Links (merge dicts) ---
    links, link_sources = _merge_dicts(records, "links")
    source_map["links"] = link_sources

    # --- Generate deterministic candidate ID ---
    id_keys = list(emails) if emails else []
    if full_name:
        id_keys.append(full_name)
    candidate_id = generate_candidate_id(*id_keys) if id_keys else generate_candidate_id(str(id(records)))

    # --- Assemble profile ---
    profile: Dict[str, Any] = {
        "candidate_id": candidate_id,
        "full_name": full_name,
        "emails": emails,
        "phones": phones,
        "location": location,
        "links": links,
        "headline": headline,
        "years_experience": years_experience,
        "skills": skills_with_confidence,
        "experience": experience,
        "education": education,
    }

    # --- Confidence ---
    overall_confidence = compute_overall_confidence(
        profile, contributing_sources, source_map,
    )
    profile["overall_confidence"] = overall_confidence

    # --- Provenance ---
    provenance = build_provenance_list(profile, source_map)
    profile["provenance"] = provenance

    return profile


def merge_candidates(candidates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Full merge pipeline: group → merge each group → return profiles."""
    groups = group_candidates(candidates)
    merged = [merge_group(group) for group in groups]
    logger.info("Merged into %d canonical profiles", len(merged))
    return merged
