"""
Append-only integrity / chain-of-custody log for forensic operations.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional


class IntegrityLog:
    """JSONL log where each line is an action record with optional content hash."""

    def __init__(self, log_path: Path):
        self.log_path = Path(log_path)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._prev_hash: Optional[str] = None
        if self.log_path.exists():
            self._load_last_hash()

    def _load_last_hash(self) -> None:
        try:
            lines = self.log_path.read_text(encoding="utf-8").strip().splitlines()
            if lines:
                last = json.loads(lines[-1])
                self._prev_hash = last.get("record_sha256")
        except (json.JSONDecodeError, OSError):
            self._prev_hash = None

    def append(self, action: str, details: Dict[str, Any]) -> Dict[str, Any]:
        """Append one record; returns the full record including chain hash."""
        record = {
            "ts_utc": datetime.now(timezone.utc).isoformat(),
            "action": action,
            "details": details,
            "prev_record_sha256": self._prev_hash,
        }
        canonical = json.dumps(record, sort_keys=True, ensure_ascii=False)
        record["record_sha256"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        self._prev_hash = record["record_sha256"]
        return record
