"""Append-only, hash-chained audit log.

This is both the operational debugging tool and the compliance artifact Section C2
describes: one JSON record per meaningful event, each record referencing the
previous record's hash so any deletion or edit is detectable (tamper-evidence).
PHI is redacted before anything is written.

Records are written as canonical JSON (sorted keys, no spaces) so the hash can be
recomputed byte-for-byte during verification.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from typing import Any, Callable

from .logging_redaction import redact

GENESIS_HASH = "0" * 64


def _canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def _hash(prev_hash: str, record_without_hash: dict[str, Any]) -> str:
    return hashlib.sha256(
        (prev_hash + _canonical(record_without_hash)).encode("utf-8")
    ).hexdigest()


class AuditLog:
    """Appends hash-chained records to a JSONL file."""

    def __init__(
        self,
        path: str,
        *,
        now_fn: Callable[[], str] | None = None,
        redactor: Callable[[Any], Any] = redact,
    ) -> None:
        self.path = path
        self._now = now_fn or (lambda: datetime.now(timezone.utc).isoformat())
        self._redact = redactor
        self._last_hash = self._read_last_hash()

    def _read_last_hash(self) -> str:
        last = GENESIS_HASH
        if not os.path.exists(self.path):
            return last
        with open(self.path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    last = json.loads(line)["hash"]
        return last

    def append(
        self,
        *,
        trace_id: str,
        action: str,
        resource: str,
        actor: str = "system",
        payload: Any | None = None,
        outcome: str | None = None,
    ) -> dict[str, Any]:
        """Write one redacted, hash-linked record; return it."""
        record: dict[str, Any] = {
            "timestamp": self._now(),
            "trace_id": trace_id,
            "actor": actor,
            "action": action,
            "resource": resource,
            "payload": self._redact(payload if payload is not None else {}),
            "outcome": outcome,
            "prev_hash": self._last_hash,
        }
        record["hash"] = _hash(self._last_hash, _without_hash(record))
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write(_canonical(record) + "\n")
        self._last_hash = record["hash"]
        return record

    @staticmethod
    def verify(path: str) -> bool:
        """Return True iff the chain is intact (no edited or deleted records)."""
        prev = GENESIS_HASH
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                if rec.get("prev_hash") != prev:
                    return False
                if rec.get("hash") != _hash(prev, _without_hash(rec)):
                    return False
                prev = rec["hash"]
        return True


def _without_hash(record: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in record.items() if k != "hash"}
