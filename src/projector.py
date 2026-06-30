"""
projector.py — Project and reshape output based on runtime configuration.

The projector transforms the internal canonical profile into the final
output shape dictated by ``config.json``.  It supports:

  * **Field selection** — include only the fields listed in ``config.fields``.
  * **Field renaming** — ``"path"`` is the output key; ``"from"`` resolves
    from the canonical profile (supports dot-notation and ``[]`` indexing).
  * **Confidence toggle** — ``include_confidence: false`` strips confidence.
  * **Provenance toggle** — ``include_provenance: false`` strips provenance.
  * **Missing value policy** — ``on_missing``: ``"null"`` (default),
    ``"omit"``, or ``"error"``.
"""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional

from src.utils import logger


def _resolve_path(obj: Any, path: str) -> Any:
    """Resolve a dot-notation path with optional ``[]`` array indexing.

    Examples:
        ``"full_name"``       → obj["full_name"]
        ``"emails[0]"``       → obj["emails"][0]
        ``"skills[].name"``   → [s["name"] for s in obj["skills"]]
        ``"location.city"``   → obj["location"]["city"]
    """
    if not path:
        return None

    # Handle array-of-objects projection: "skills[].name"
    bracket_all = re.match(r"^(\w+)\[\]\.(.+)$", path)
    if bracket_all:
        arr_field = bracket_all.group(1)
        sub_path = bracket_all.group(2)
        arr = obj.get(arr_field, [])
        if not isinstance(arr, list):
            return None
        return [_resolve_path(item, sub_path) for item in arr if isinstance(item, dict)]

    parts = path.replace("[", ".[").split(".")
    current = obj

    for part in parts:
        if current is None:
            return None

        # Array index: [0], [1], etc.
        idx_match = re.match(r"^\[(\d+)]$", part)
        if idx_match:
            idx = int(idx_match.group(1))
            if isinstance(current, list) and 0 <= idx < len(current):
                current = current[idx]
            else:
                return None
        else:
            if isinstance(current, dict):
                current = current.get(part)
            else:
                return None

    return current


def project_profile(
    profile: Dict[str, Any],
    config: Dict[str, Any],
) -> Dict[str, Any]:
    """Project a canonical profile into the output shape defined by config.

    If no ``fields`` key is present in the config, returns the profile as-is
    (with confidence/provenance toggled as configured).
    """
    include_confidence = config.get("include_confidence", True)
    include_provenance = config.get("include_provenance", True)
    on_missing = config.get("on_missing", "null")
    fields_spec = config.get("fields")

    if fields_spec is None:
        # No projection — return full profile with toggles applied
        result = copy.deepcopy(profile)
        if not include_confidence:
            result.pop("overall_confidence", None)
            # Remove confidence from skills
            for skill in result.get("skills", []):
                if isinstance(skill, dict):
                    skill.pop("confidence", None)
                    skill.pop("sources", None)
        if not include_provenance:
            result.pop("provenance", None)
        return result

    # --- Apply field projection ---
    output: Dict[str, Any] = {}

    for field_def in fields_spec:
        out_path = field_def.get("path", "")
        from_path = field_def.get("from", out_path)
        required = field_def.get("required", False)

        value = _resolve_path(profile, from_path)

        if value is None or (isinstance(value, str) and len(value) == 0):
            if on_missing == "omit":
                continue
            elif on_missing == "error":
                if required:
                    logger.error(
                        "Required field '%s' is missing for candidate %s",
                        out_path,
                        profile.get("candidate_id", "unknown"),
                    )
                continue
            else:
                # "null" — include as None
                value = None

        output[out_path] = value

    # Include confidence/provenance if toggled and not already in fields
    if include_confidence and "overall_confidence" not in output:
        output["overall_confidence"] = profile.get("overall_confidence")
    if include_provenance and "provenance" not in output:
        output["provenance"] = profile.get("provenance")

    # Remove if toggled off
    if not include_confidence:
        output.pop("overall_confidence", None)
    if not include_provenance:
        output.pop("provenance", None)

    return output


def project_all(
    profiles: List[Dict[str, Any]],
    config: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Project all profiles using the given configuration."""
    projected = [project_profile(p, config) for p in profiles]
    logger.info("Projected %d profiles using config", len(projected))
    return projected
