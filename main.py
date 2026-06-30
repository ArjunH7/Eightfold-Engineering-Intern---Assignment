#!/usr/bin/env python3
"""
main.py — CLI entry-point for the Multi-Source Candidate Data Transformer.

Pipeline stages:
  1. Extract  — pull raw records from CSV, JSON, and resume sources.
  2. Normalize — phones → E.164, dates → YYYY-MM, skills → canonical.
  3. Merge    — deduplicate by email/name, resolve conflicts by priority.
  4. Validate — email/phone format checks, required field enforcement.
  5. Project  — reshape output per runtime config (field selection, renaming).
  6. Output   — write default_output.json and custom_output.json.

Usage:
    python main.py                        # default config
    python main.py --config config.json   # custom config
    python main.py --input input/         # custom input directory
    python main.py --output output/       # custom output directory
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List

from src.extractor import extract_all
from src.normalizer import normalize_all
from src.merger import merge_candidates
from src.validator import validate_all
from src.projector import project_all
from src.utils import ensure_dir, logger, safe_read_json


# ---------------------------------------------------------------------------
# Default output configuration (no projection — all canonical fields)
# ---------------------------------------------------------------------------

DEFAULT_CONFIG: Dict[str, Any] = {
    "include_confidence": True,
    "include_provenance": True,
    "on_missing": "null",
    # No "fields" key → full canonical output
}


def run_pipeline(
    input_dir: str,
    output_dir: str,
    custom_config_path: str | None = None,
) -> None:
    """Execute the full transformation pipeline."""
    logger.info("=" * 60)
    logger.info("Multi-Source Candidate Data Transformer — Starting")
    logger.info("=" * 60)

    # ------------------------------------------------------------------
    # Stage 1: Extract
    # ------------------------------------------------------------------
    logger.info("Stage 1/6: Extracting candidates from %s", input_dir)
    raw_candidates = extract_all(input_dir)

    if not raw_candidates:
        logger.warning("No candidates extracted from any source. Exiting.")
        _write_output(output_dir, "default_output.json", [])
        if custom_config_path:
            _write_output(output_dir, "custom_output.json", [])
        return

    # ------------------------------------------------------------------
    # Stage 2: Normalize
    # ------------------------------------------------------------------
    logger.info("Stage 2/6: Normalizing %d raw records", len(raw_candidates))
    normalized = normalize_all(raw_candidates)

    # ------------------------------------------------------------------
    # Stage 3: Merge
    # ------------------------------------------------------------------
    logger.info("Stage 3/6: Merging duplicate candidates")
    merged = merge_candidates(normalized)

    # ------------------------------------------------------------------
    # Stage 4: Validate
    # ------------------------------------------------------------------
    logger.info("Stage 4/6: Validating merged profiles")
    validated, warnings = validate_all(merged)

    # ------------------------------------------------------------------
    # Stage 5a: Default output (full canonical schema)
    # ------------------------------------------------------------------
    logger.info("Stage 5/6: Projecting output")
    default_output = project_all(validated, DEFAULT_CONFIG)
    _write_output(output_dir, "default_output.json", default_output)

    # ------------------------------------------------------------------
    # Stage 5b: Custom output (config-driven projection)
    # ------------------------------------------------------------------
    if custom_config_path:
        custom_config = safe_read_json(custom_config_path)
        if custom_config is None:
            logger.error("Could not read custom config: %s", custom_config_path)
            custom_config = DEFAULT_CONFIG
    else:
        # Use the bundled config.json if it exists
        bundled = os.path.join(os.path.dirname(__file__), "config.json")
        custom_config = safe_read_json(bundled) if os.path.isfile(bundled) else DEFAULT_CONFIG

    custom_output = project_all(validated, custom_config)
    _write_output(output_dir, "custom_output.json", custom_output)

    # ------------------------------------------------------------------
    # Stage 6: Summary
    # ------------------------------------------------------------------
    logger.info("=" * 60)
    logger.info("Pipeline complete!")
    logger.info("  Candidates extracted : %d", len(raw_candidates))
    logger.info("  Merged profiles      : %d", len(validated))
    logger.info("  Validation warnings  : %d", len(warnings))
    logger.info("  Output directory     : %s", os.path.abspath(output_dir))
    logger.info("=" * 60)
    
    _print_summary_table(validated)


def _print_summary_table(profiles: List[Dict[str, Any]]) -> None:
    """Print a clean ASCII table summarizing the final profiles."""
    if not profiles:
        return
        
    print("\n" + "=" * 85)
    print(f"{'CANDIDATE ID':<18} | {'NAME':<20} | {'PRIMARY EMAIL':<25} | {'CONFIDENCE':<10}")
    print("-" * 85)
    
    for p in profiles:
        cid = p.get("candidate_id", "")
        name = p.get("full_name") or "N/A"
        
        emails = p.get("emails", [])
        email = emails[0] if emails else "N/A"
        
        conf = p.get("overall_confidence", 0.0)
        
        # Truncate for display
        name = (name[:17] + "...") if len(name) > 20 else name
        email = (email[:22] + "...") if len(email) > 25 else email
        
        print(f"{cid:<18} | {name:<20} | {email:<25} | {conf:<10.2f}")
    
    print("=" * 85 + "\n")


def _write_output(output_dir: str, filename: str, data: List[Dict[str, Any]]) -> None:
    """Write JSON output to file."""
    ensure_dir(output_dir)
    path = os.path.join(output_dir, filename)
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False, default=str)
        logger.info("Wrote %s (%d profiles)", path, len(data))
    except OSError as exc:
        logger.error("Failed to write %s: %s", path, exc)


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Multi-Source Candidate Data Transformer",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Path to custom config.json for output projection (default: bundled config.json)",
    )
    parser.add_argument(
        "--input",
        type=str,
        default="input",
        help="Path to input directory containing source files (default: input/)",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="output",
        help="Path to output directory (default: output/)",
    )
    return parser.parse_args()


def main() -> None:
    """Main entry-point."""
    args = parse_args()
    try:
        run_pipeline(
            input_dir=args.input,
            output_dir=args.output,
            custom_config_path=args.config,
        )
    except Exception as exc:
        logger.exception("Fatal error in pipeline: %s", exc)
        sys.exit(1)


if __name__ == "__main__":
    main()
