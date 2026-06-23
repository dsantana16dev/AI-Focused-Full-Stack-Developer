"""Audit log tests — hash chain integrity, tamper detection, redaction."""

from __future__ import annotations

import json

from care_os.audit import AuditLog
from care_os.logging_redaction import REDACTED


def test_chain_verifies_after_appends(tmp_path):
    path = str(tmp_path / "audit.jsonl")
    log = AuditLog(path, now_fn=lambda: "2026-06-23T00:00:00Z")
    log.append(trace_id="t1", action="a", resource="r")
    log.append(trace_id="t1", action="b", resource="r")
    log.append(trace_id="t1", action="c", resource="r")
    assert AuditLog.verify(path) is True


def test_links_reference_previous_hash(tmp_path):
    path = str(tmp_path / "audit.jsonl")
    log = AuditLog(path, now_fn=lambda: "2026-06-23T00:00:00Z")
    r1 = log.append(trace_id="t1", action="a", resource="r")
    r2 = log.append(trace_id="t1", action="b", resource="r")
    assert r2["prev_hash"] == r1["hash"]


def test_tamper_is_detected(tmp_path):
    path = str(tmp_path / "audit.jsonl")
    log = AuditLog(path, now_fn=lambda: "2026-06-23T00:00:00Z")
    log.append(trace_id="t1", action="a", resource="r", outcome="ok")
    log.append(trace_id="t1", action="b", resource="r", outcome="ok")

    records = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
    records[0]["outcome"] = "tampered"
    with open(path, "w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, sort_keys=True, separators=(",", ":")) + "\n")

    assert AuditLog.verify(path) is False


def test_payload_phi_is_redacted(tmp_path):
    path = str(tmp_path / "audit.jsonl")
    log = AuditLog(path, now_fn=lambda: "2026-06-23T00:00:00Z")
    rec = log.append(
        trace_id="t1", action="intake", resource="Jane",
        payload={"date_of_birth": "1944-02-11", "ssn": "123-45-6789", "state": "CA"},
    )
    assert rec["payload"]["date_of_birth"] == REDACTED
    assert rec["payload"]["ssn"] == REDACTED
    assert rec["payload"]["state"] == "CA"
