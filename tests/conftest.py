from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest

from app.config import Settings
from app.index import KnowledgeIndex

ROOT = Path(__file__).resolve().parents[1]


class HashEmbedder:
    async def embed(self, texts: list[str]) -> list[list[float]]:
        vectors = []
        for text in texts:
            vector = [0.0] * 128
            for token in re.findall(r"[a-z0-9]+", text.lower()):
                slot = int(hashlib.sha256(token.encode()).hexdigest()[:8], 16) % len(vector)
                vector[slot] += 1.0
            vectors.append(vector)
        return vectors


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        knowledge_dir=ROOT / "knowledge",
        database_path=tmp_path / "knowledge.sqlite3",
        audit_path=tmp_path / "audit.jsonl",
        ollama_url="http://localhost:11434",
        chat_model="test-model",
        embedding_model="test-embedding",
        api_keys={"hr_key": "hr", "finance_key": "finance", "general_key": "general"},
        revoked_keys=frozenset({"revoked_key"}),
    )


@pytest.fixture
async def indexed_knowledge(settings: Settings) -> KnowledgeIndex:
    index = KnowledgeIndex(settings.database_path, settings.knowledge_dir, HashEmbedder())
    await index.ensure_index()
    return index
