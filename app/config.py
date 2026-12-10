from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    knowledge_dir: Path
    database_path: Path
    audit_path: Path
    ollama_url: str
    chat_model: str
    embedding_model: str
    api_keys: dict[str, str]
    revoked_keys: frozenset[str]

    @classmethod
    def from_env(cls) -> Settings:
        default_keys = {
            "hr_key": "hr",
            "finance_key": "finance",
            "general_key": "general",
        }
        raw_keys = os.getenv("API_KEYS_JSON")
        api_keys = json.loads(raw_keys) if raw_keys else default_keys
        if not isinstance(api_keys, dict) or not all(
            isinstance(key, str) and isinstance(team, str) for key, team in api_keys.items()
        ):
            raise ValueError("API_KEYS_JSON must be a JSON object mapping keys to teams")
        if any(team not in {"hr", "finance", "general"} for team in api_keys.values()):
            raise ValueError("API_KEYS_JSON contains an unsupported team")

        raw_revoked = os.getenv("REVOKED_API_KEYS", "[]")
        revoked = json.loads(raw_revoked)
        if not isinstance(revoked, list) or not all(isinstance(key, str) for key in revoked):
            raise ValueError("REVOKED_API_KEYS must be a JSON array of keys")

        return cls(
            knowledge_dir=Path(os.getenv("KNOWLEDGE_DIR", str(ROOT / "knowledge"))),
            database_path=Path(
                os.getenv("DATABASE_PATH", str(ROOT / "data" / "knowledge.sqlite3"))
            ),
            audit_path=Path(os.getenv("AUDIT_PATH", str(ROOT / "data" / "audit.jsonl"))),
            ollama_url=os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/"),
            chat_model=os.getenv("CHAT_MODEL", "qwen2.5:3b"),
            embedding_model=os.getenv("EMBEDDING_MODEL", "nomic-embed-text"),
            api_keys=api_keys,
            revoked_keys=frozenset(revoked),
        )
