"""
test_normalizer.py — Unit tests for the normalizer module.

Tests cover:
  * Phone number normalization to E.164
  * Date normalization to YYYY-MM
  * Skill canonicalization
  * Email deduplication and lowering
  * Location string parsing
"""

from __future__ import annotations

import pytest
from src.normalizer import normalize_phone, normalize_date, normalize_candidate
from src.utils import canonicalize_skill, parse_location_string


# ---------------------------------------------------------------------------
# Phone normalization
# ---------------------------------------------------------------------------

class TestNormalizePhone:
    """Tests for normalize_phone()."""

    def test_us_phone_with_country_code(self):
        result = normalize_phone("+1-555-123-4567")
        assert result == "+15551234567"

    def test_us_phone_parentheses(self):
        result = normalize_phone("(555) 987-6543")
        assert result == "+15559876543"

    def test_us_phone_dots(self):
        result = normalize_phone("555.123.4567")
        assert result == "+15551234567"

    def test_uk_phone(self):
        result = normalize_phone("+44 20 7946 0958")
        assert result == "+442079460958"

    def test_empty_phone(self):
        assert normalize_phone("") is None

    def test_none_phone(self):
        assert normalize_phone(None) is None

    def test_garbage_phone(self):
        result = normalize_phone("abc")
        assert result is None


# ---------------------------------------------------------------------------
# Date normalization
# ---------------------------------------------------------------------------

class TestNormalizeDate:
    """Tests for normalize_date()."""

    def test_yyyy_mm_dash(self):
        assert normalize_date("2020-01") == "2020-01"

    def test_yyyy_mm_slash(self):
        assert normalize_date("2020/6") == "2020-06"

    def test_month_name_year(self):
        assert normalize_date("Jan 2020") == "2020-01"

    def test_full_month_name(self):
        assert normalize_date("December 2019") == "2019-12"

    def test_year_only(self):
        assert normalize_date("2020") == "2020-01"

    def test_present(self):
        assert normalize_date("Present") is None

    def test_current(self):
        assert normalize_date("current") is None

    def test_empty(self):
        assert normalize_date("") is None

    def test_none(self):
        assert normalize_date(None) is None


# ---------------------------------------------------------------------------
# Skill canonicalization
# ---------------------------------------------------------------------------

class TestCanonicalizeSkill:
    """Tests for canonicalize_skill()."""

    def test_python_lowercase(self):
        assert canonicalize_skill("python") == "Python"

    def test_aws_alias(self):
        assert canonicalize_skill("Amazon Web Services") == "AWS"

    def test_ml_abbreviation(self):
        assert canonicalize_skill("ML") == "Machine Learning"

    def test_kubernetes_alias(self):
        assert canonicalize_skill("k8s") == "Kubernetes"

    def test_unknown_skill_title_cased(self):
        assert canonicalize_skill("some new skill") == "Some New Skill"

    def test_whitespace_trimmed(self):
        assert canonicalize_skill("  python  ") == "Python"


# ---------------------------------------------------------------------------
# Location parsing
# ---------------------------------------------------------------------------

class TestParseLocation:
    """Tests for parse_location_string()."""

    def test_city_state_us(self):
        result = parse_location_string("San Francisco, CA")
        assert result["city"] == "San Francisco"
        assert result["region"] == "CA"
        assert result["country"] == "US"

    def test_city_country_uk(self):
        result = parse_location_string("London, UK")
        assert result["city"] == "London"
        assert result["country"] == "GB"  # Normalized

    def test_empty_string(self):
        result = parse_location_string("")
        assert result["city"] is None

    def test_none_input(self):
        result = parse_location_string(None)
        assert result["city"] is None


# ---------------------------------------------------------------------------
# Full candidate normalization
# ---------------------------------------------------------------------------

class TestNormalizeCandidate:
    """Tests for normalize_candidate() — integrated normalization."""

    def test_email_lowered_and_deduped(self):
        candidate = {
            "_source": "test",
            "emails": ["Alice@Test.COM", "alice@test.com", "OTHER@test.com"],
            "phones": [],
            "skills_raw": [],
        }
        result = normalize_candidate(candidate)
        assert result["emails"] == ["alice@test.com", "other@test.com"]

    def test_skills_canonicalized_and_deduped(self):
        candidate = {
            "_source": "test",
            "emails": [],
            "phones": [],
            "skills_raw": ["python", "Python", "ML", "machine learning"],
        }
        result = normalize_candidate(candidate)
        assert "Python" in result["skills"]
        assert "Machine Learning" in result["skills"]
        assert len(result["skills"]) == 2  # Deduped

    def test_phones_normalized(self):
        candidate = {
            "_source": "test",
            "emails": [],
            "phones": ["+1-555-123-4567", "(555) 123-4567"],
            "skills_raw": [],
        }
        result = normalize_candidate(candidate)
        # Both should normalize to the same E.164 → deduplicated to 1
        assert len(result["phones"]) == 1
        assert result["phones"][0] == "+15551234567"
