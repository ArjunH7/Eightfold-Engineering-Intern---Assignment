"""
test_merger.py — Unit tests for the candidate merge logic.

Tests cover:
  * Grouping by shared email
  * Grouping by shared name
  * Source-priority conflict resolution
  * List union (emails, phones, skills)
  * Deterministic candidate ID generation
  * Single-record pass-through
  * Empty input handling
"""

from __future__ import annotations

import pytest
from src.merger import group_candidates, merge_group, merge_candidates


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_record(
    source: str = "recruiter_csv",
    name: str = "Test User",
    emails: list | None = None,
    phones: list | None = None,
    skills: list | None = None,
    headline: str | None = None,
    location: dict | None = None,
    experience: list | None = None,
    education: list | None = None,
    years_experience: int | None = None,
    links: dict | None = None,
) -> dict:
    return {
        "_source": source,
        "full_name": name,
        "emails": emails or [],
        "phones": phones or [],
        "skills": skills or [],
        "headline": headline,
        "location": location or {"city": None, "region": None, "country": None},
        "experience": experience or [],
        "education": education or [],
        "years_experience": years_experience,
        "links": links or {},
    }


# ---------------------------------------------------------------------------
# Grouping tests
# ---------------------------------------------------------------------------

class TestGroupCandidates:
    """Tests for group_candidates()."""

    def test_group_by_shared_email(self):
        """Records sharing an email should be in the same group."""
        records = [
            _make_record(emails=["alice@test.com"], name="Alice"),
            _make_record(emails=["alice@test.com"], name="Alice J", source="github"),
        ]
        groups = group_candidates(records)
        assert len(groups) == 1
        assert len(groups[0]) == 2

    def test_group_by_shared_name(self):
        """Records with the same name (case-insensitive) should group."""
        records = [
            _make_record(emails=["a@test.com"], name="Alice Johnson"),
            _make_record(emails=["b@test.com"], name="alice johnson", source="github"),
        ]
        groups = group_candidates(records)
        assert len(groups) == 1

    def test_no_group_different_candidates(self):
        """Records with different names and emails remain separate."""
        records = [
            _make_record(emails=["alice@test.com"], name="Alice"),
            _make_record(emails=["bob@test.com"], name="Bob"),
        ]
        groups = group_candidates(records)
        assert len(groups) == 2

    def test_transitive_merge(self):
        """A shares email with B, B shares name with C → all three merge."""
        records = [
            _make_record(emails=["shared@test.com"], name="Alice"),
            _make_record(emails=["shared@test.com", "other@test.com"], name="Bob Smith"),
            _make_record(emails=["unique@test.com"], name="Bob Smith"),
        ]
        groups = group_candidates(records)
        assert len(groups) == 1
        assert len(groups[0]) == 3

    def test_empty_input(self):
        """Empty list should produce empty output."""
        assert group_candidates([]) == []

    def test_single_record(self):
        """Single record should produce a single group of one."""
        records = [_make_record(emails=["solo@test.com"])]
        groups = group_candidates(records)
        assert len(groups) == 1
        assert len(groups[0]) == 1


# ---------------------------------------------------------------------------
# Merge tests
# ---------------------------------------------------------------------------

class TestMergeGroup:
    """Tests for merge_group() — conflict resolution and field merging."""

    def test_priority_resolution_resume_wins(self):
        """Resume should win over recruiter CSV for scalar fields."""
        records = [
            _make_record(
                source="recruiter_csv",
                name="Alice J",
                headline="Engineer",
                emails=["alice@test.com"],
            ),
            _make_record(
                source="resume",
                name="Alice Johnson",
                headline="Senior Software Engineer",
                emails=["alice@test.com"],
            ),
        ]
        merged = merge_group(records)
        assert merged["full_name"] == "Alice Johnson"
        assert merged["headline"] == "Senior Software Engineer"

    def test_priority_resolution_csv_wins_over_github(self):
        """Recruiter CSV should win over GitHub."""
        records = [
            _make_record(
                source="github",
                name="Bob",
                headline="Code monkey",
                emails=["bob@test.com"],
            ),
            _make_record(
                source="recruiter_csv",
                name="Bob Smith",
                headline="Data Scientist",
                emails=["bob@test.com"],
            ),
        ]
        merged = merge_group(records)
        assert merged["full_name"] == "Bob Smith"
        assert merged["headline"] == "Data Scientist"

    def test_email_union(self):
        """Emails from all sources should be merged (union)."""
        records = [
            _make_record(emails=["a@test.com"], source="resume"),
            _make_record(emails=["b@test.com"], source="recruiter_csv"),
            _make_record(emails=["a@test.com", "c@test.com"], source="github", name="Test User"),
        ]
        merged = merge_group(records)
        email_set = set(merged["emails"])
        assert email_set == {"a@test.com", "b@test.com", "c@test.com"}

    def test_phone_union(self):
        """Phones from all sources should be merged."""
        records = [
            _make_record(phones=["+15551234567"], emails=["t@test.com"]),
            _make_record(phones=["+15559876543"], emails=["t@test.com"], source="resume"),
        ]
        merged = merge_group(records)
        assert len(merged["phones"]) == 2

    def test_skill_union_with_confidence(self):
        """Skills should be unioned, each with a confidence score."""
        records = [
            _make_record(
                skills=["Python", "Docker"],
                emails=["t@test.com"],
                source="resume",
            ),
            _make_record(
                skills=["Python", "AWS"],
                emails=["t@test.com"],
                source="github",
            ),
        ]
        merged = merge_group(records)
        skill_names = [s["name"] for s in merged["skills"]]
        assert "Python" in skill_names
        assert "Docker" in skill_names
        assert "AWS" in skill_names

        # Python should have higher confidence (2 sources)
        python_skill = next(s for s in merged["skills"] if s["name"] == "Python")
        docker_skill = next(s for s in merged["skills"] if s["name"] == "Docker")
        assert python_skill["confidence"] >= docker_skill["confidence"]

    def test_deterministic_candidate_id(self):
        """Same inputs should always produce the same candidate_id."""
        records = [_make_record(emails=["stable@test.com"], name="Stable User")]
        id1 = merge_group(records)["candidate_id"]
        id2 = merge_group(records)["candidate_id"]
        assert id1 == id2
        assert id1.startswith("cand_")

    def test_provenance_present(self):
        """Merged profile should contain provenance records."""
        records = [_make_record(emails=["p@test.com"], source="resume")]
        merged = merge_group(records)
        assert "provenance" in merged
        assert isinstance(merged["provenance"], list)
        assert len(merged["provenance"]) > 0

    def test_overall_confidence_present(self):
        """Merged profile should have an overall_confidence score."""
        records = [_make_record(emails=["c@test.com"], source="resume")]
        merged = merge_group(records)
        assert "overall_confidence" in merged
        assert 0.0 <= merged["overall_confidence"] <= 1.0


# ---------------------------------------------------------------------------
# Full pipeline merge tests
# ---------------------------------------------------------------------------

class TestMergeCandidates:
    """Integration tests for the complete merge_candidates() function."""

    def test_end_to_end_dedup(self):
        """Duplicate candidates should be merged into one profile."""
        records = [
            _make_record(emails=["dup@test.com"], name="Dup User", source="resume"),
            _make_record(emails=["dup@test.com"], name="Dup User", source="recruiter_csv"),
            _make_record(emails=["unique@test.com"], name="Unique User", source="github"),
        ]
        profiles = merge_candidates(records)
        assert len(profiles) == 2

    def test_empty_input_returns_empty(self):
        assert merge_candidates([]) == []

    def test_single_candidate_passthrough(self):
        """A single record should pass through as-is (with metadata added)."""
        records = [_make_record(emails=["solo@test.com"], name="Solo")]
        profiles = merge_candidates(records)
        assert len(profiles) == 1
        assert profiles[0]["full_name"] == "Solo"
