"""Redaction tests — including the nested-in-a-list case from Section D1."""

from __future__ import annotations

from care_os.logging_redaction import REDACTED, redact


def test_redacts_top_level_secret():
    out = redact({"api_key": "sk-123", "model": "claude-opus-4-8"})
    assert out["api_key"] == REDACTED
    assert out["model"] == "claude-opus-4-8"


def test_redacts_nested_dict():
    out = redact({"resident": {"name": "Jane", "ssn": "123-45-6789"}})
    assert out["resident"]["ssn"] == REDACTED
    assert out["resident"]["name"] == "Jane"


def test_redacts_sensitive_field_nested_in_a_list():
    # The exact gap adversarial self-review found in D1.
    payload = {"contacts": [{"emergency_contact_phone": "555-0100", "relation": "son"}]}
    out = redact(payload)
    assert out["contacts"][0]["emergency_contact_phone"] == REDACTED
    assert out["contacts"][0]["relation"] == "son"


def test_non_sensitive_values_preserved():
    payload = {"conditions": ["hypertension"], "count": 3, "ok": True}
    assert redact(payload) == payload
