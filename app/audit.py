from __future__ import annotations

import json
import re
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_lock = threading.Lock()
_secret_pattern = re.compile(r"(?i)(api[_ -]?key\s*[:=]\s*)\S+")


class AuditLog:
    def __init__(self, path: Path, secret_values: tuple[str, ...] = ()):
        self.path = path
        self.secret_values = tuple(
            sorted((secret for secret in secret_values if secret), key=len, reverse=True)
        )

    def record(
        self,
        *,
        team: str,
        tool: str,
        query: str,
        outcome: str,
        key_id: str | None = None,
        status_code: int,
    ) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        clean_query = _secret_pattern.sub(r"\1[REDACTED]", query)
        for secret in self.secret_values:
            clean_query = clean_query.replace(secret, "[REDACTED]")
        entry: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "team": team,
            "tool": tool,
            "query": clean_query[:2000],
            "outcome": outcome,
            "status_code": status_code,
        }
        if key_id:
            entry["key_id"] = key_id

        with _lock, self.path.open("a", encoding="utf-8") as audit_file:
            audit_file.write(json.dumps(entry, ensure_ascii=True) + "\n")
