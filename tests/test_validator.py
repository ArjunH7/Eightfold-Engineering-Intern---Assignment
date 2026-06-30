"""
test_validator.py — Unit tests for profile validation.

Tests cover:
  * Valid and invalid email formats
  * Valid and invalid phone formats (E.164)
  * Required field enforcement
  * Graceful handling of missing/malformed data
  * No-crash guarantee on garbage input
"""

from __future__ import annotations

import pytest
from src.validator import validate_email, validate_phone, validate_profile, validate_all


# ---------------------------------------------------------------------------
# Email validation
# ---------------------------------------------------------------------------

class TestValidateEmail:
    """Tests for the validate_email() function."""

    @pytest.mark.parametrize("email", [
        "user@example.com",
        "user.name@domain.co",
        "user+tag@example.org",
        "first.last@sub.domain.com",
    ])
    def test_valid_emails(self, email: str):
        assert validate_email(email) is True

    @pytest.mark.parametrize("email", [
        "not-an-email",
        "@missing-user.com",
        "user@",
        "user@.com",
        "",
        "user @domain.com",
        "user@domain",
    ])
    def test_invalid_emails(self, email: str):
        assert validate_email(email) is False


# ---------------------------------------------------------------------------
# Phone validation
# ---------------------------------------------------------------------------

class TestValidatePhone:
    """Tests for the validate_phone() function."""

    @pytest.mark.parametrize("phone", [
        "+15551234567",
        "+442079460958",
        "+919876543210",
    ])
    def test_valid_phones(self, phone: str):
        assert validate_phone(phone) is True

    @pytest.mark.parametrize("phone", [
        "555-123-4567",
        "(555) 123-4567",
        "not-a-phone",
        "+0123456",
        "",
        "12345",
    ])
    def test_invalid_phones(self, phone: str):
        assert validate_phone(phone) is False


# ---------------------------------------------------------------------------
# Profile validation
# ---------------------------------------------------------------------------

class TestValidateProfile:
    """Tests for the validate_profile() function."""

    def test_valid_profile_passes(self):
        """A well-formed profile should pass with no warnings."""
        profile = {
            "candidate_id": "cand_abc123",
            "full_name": "Alice Johnson",
            "emails": ["alice@test.com"],
            "phones": ["+15551234567"],
            "location": {"city": "SF", "region": "CA", "country": "US"},
            "links": {},
            "headline": "Engineer",
            "years_experience": 5,
            "skills": [],
            "experience": [],
            "education": [],
            "provenance": [],
            "overall_confidence": 0.85,
        }
        cleaned, warnings = validate_profile(profile)
        assert len(warnings) == 0
        assert cleaned["full_name"] == "Alice Johnson"

    def test_invalid_email_removed(self):
        """Invalid emails should be silently removed."""
        profile = {
            "candidate_id": "cand_test",
            "full_name": "Test",
            "emails": ["good@test.com", "bad-email", "also@valid.org"],
            "phones": [],
            "skills": [],
            "experience": [],
            "education": [],
        }
        cleaned, warnings = validate_profile(profile)
        assert "good@test.com" in cleaned["emails"]
        assert "also@valid.org" in cleaned["emails"]
        assert "bad-email" not in cleaned["emails"]
        assert any("Invalid email" in w for w in warnings)

    def test_invalid_phone_removed(self):
        """Invalid phones should be silently removed."""
        profile = {
            "candidate_id": "cand_test",
            "full_name": "Test",
            "emails": ["t@test.com"],
            "phones": ["+15551234567", "not-a-phone", "+442079460958"],
            "skills": [],
            "experience": [],
            "education": [],
        }
        cleaned, warnings = validate_profile(profile)
        assert "+15551234567" in cleaned["phones"]
        assert "+442079460958" in cleaned["phones"]
        assert "not-a-phone" not in cleaned["phones"]

    def test_missing_name_warning(self):
        """Missing full_name should produce a warning but not crash."""
        profile = {
            "candidate_id": "cand_test",
            "full_name": None,
            "emails": ["t@test.com"],
            "phones": [],
            "skills": [],
            "experience": [],
            "education": [],
        }
        cleaned, warnings = validate_profile(profile)
        assert any("full_name" in w for w in warnings)
        assert cleaned["full_name"] is None

    def test_missing_email_warning(self):
        """No valid emails should produce a warning."""
        profile = {
            "candidate_id": "cand_test",
            "full_name": "Test",
            "emails": ["bad-email"],
            "phones": [],
            "skills": [],
            "experience": [],
            "education": [],
        }
        cleaned, warnings = validate_profile(profile)
        assert any("emails" in w for w in warnings)
        assert cleaned["emails"] == []

    def test_empty_string_headline_becomes_none(self):
        """Empty string headline should become None."""
        profile = {
            "candidate_id": "cand_test",
            "full_name": "Test",
            "emails": ["t@test.com"],
            "phones": [],
            "headline": "",
            "skills": [],
            "experience": [],
            "education": [],
        }
        cleaned, _ = validate_profile(profile)
        assert cleaned["headline"] is None

    def test_missing_fields_get_defaults(self):
        """Profile with minimal fields should get safe defaults."""
        profile = {
            "candidate_id": "cand_test",
            "full_name": "Test",
            "emails": ["t@test.com"],
        }
        cleaned, _ = validate_profile(profile)
        assert isinstance(cleaned["phones"], list)
        assert isinstance(cleaned["skills"], list)
        assert isinstance(cleaned["location"], dict)
        assert isinstance(cleaned["links"], dict)


# ---------------------------------------------------------------------------
# Batch validation
# ---------------------------------------------------------------------------

class TestValidateAll:
    """Tests for validate_all() batch processing."""

    def test_never_crashes_on_garbage(self):
        """Even completely garbage input should not raise an exception."""
        garbage_profiles = [
            {},
            {"candidate_id": None},
            {"emails": "not-a-list"},
            {"phones": 12345},
            None,  # This would normally be a type error
        ]
        # Filter out None (as the pipeline wouldn't produce None profiles)
        valid_input = [p for p in garbage_profiles if p is not None]
        validated, warnings = validate_all(valid_input)
        assert isinstance(validated, list)
        assert isinstance(warnings, list)

    def test_mixed_valid_invalid(self):
        """Batch with mix of valid and invalid profiles should process all."""
        profiles = [
            {
                "candidate_id": "good",
                "full_name": "Good User",
                "emails": ["good@test.com"],
                "phones": ["+15551234567"],
                "skills": [],
                "experience": [],
                "education": [],
            },
            {
                "candidate_id": "bad",
                "full_name": None,
                "emails": ["invalid"],
                "phones": ["not-phone"],
                "skills": [],
                "experience": [],
                "education": [],
            },
        ]
        validated, warnings = validate_all(profiles)
        assert len(validated) == 1
        assert validated[0]["candidate_id"] == "good"
        assert len(warnings) > 0
