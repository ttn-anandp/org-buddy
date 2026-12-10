from __future__ import annotations

from pathlib import Path

from app.config import Settings
from app.ollama import OllamaClient


async def test_complete_uses_schema_and_bounds_generation(monkeypatch):
    requests = []

    class FakeResponse:
        @staticmethod
        def raise_for_status():
            return None

        @staticmethod
        def json():
            return {"message": {"content": '{"query":"annual leave"}'}}

    class FakeAsyncClient:
        def __init__(self, timeout):
            self.timeout = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return None

        async def post(self, url, json):
            requests.append((url, json))
            return FakeResponse()

    monkeypatch.setattr("app.ollama.httpx.AsyncClient", FakeAsyncClient)
    settings = Settings(
        knowledge_dir=Path("."),
        database_path=Path("knowledge.sqlite3"),
        audit_path=Path("audit.jsonl"),
        ollama_url="http://ollama",
        chat_model="qwen2.5:3b",
        embedding_model="nomic-embed-text",
        api_keys={},
        revoked_keys=frozenset(),
    )
    client = OllamaClient(settings)
    schema = {"type": "object", "properties": {"query": {"type": "string"}}}

    result = await client.complete("system", "user", schema)

    assert result == '{"query":"annual leave"}'
    assert requests[0][1]["format"] == schema
    assert requests[0][1]["options"]["num_predict"] == 128
    assert requests[0][1]["keep_alive"] == "30m"
