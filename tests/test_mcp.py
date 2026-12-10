from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from mcp.server.fastmcp import Context
from mcp.shared.exceptions import McpError

from app import mcp_server
from app.audit import AuditLog


def _context(api_key: str) -> Context:
    request = SimpleNamespace(headers={"x-api-key": api_key})
    request_context = SimpleNamespace(request=request)
    return Context.model_construct(
        _request_context=request_context,
        _fastmcp=mcp_server.mcp,
    )


@pytest.fixture
def configured_mcp(settings, indexed_knowledge, monkeypatch):
    class RefusingAgent:
        async def assess_evidence(self, question, results):
            return False, "", []

    runtime = replace(
        mcp_server.services,
        settings=settings,
        index=indexed_knowledge,
        agent=RefusingAgent(),
        audit=AuditLog(settings.audit_path),
    )
    monkeypatch.setattr(mcp_server, "services", runtime)
    return runtime


async def test_mcp_search_and_source_list_are_team_filtered(configured_mcp):
    response = await mcp_server.search_knowledge("salary bands Band C", _context("finance_key"))
    assert response == {"results": [], "message": "I don't know."}
    missing = await mcp_server.search_knowledge(
        "What is the company's policy on pets in the office?", _context("general_key")
    )
    assert missing == {"results": [], "message": "I don't know."}

    sources = await mcp_server.list_sources(_context("general_key"))
    assert len(sources["sources"]) == 5
    assert all(source["team"] == "all" for source in sources["sources"])


async def test_restricted_and_missing_mcp_sections_are_identical(configured_mcp):
    messages = []
    codes = []
    for doc_id in ("hr-salary-bands", "made-up-document"):
        with pytest.raises(McpError) as raised:
            await mcp_server.get_document_section(doc_id, "Band Structure", _context("finance_key"))
        messages.append(raised.value.error.message)
        codes.append(raised.value.error.code)
    assert messages == ["I don't know.", "I don't know."]
    assert codes == [-32004, -32004]
    audit = configured_mcp.settings.audit_path.read_text(encoding="utf-8")
    assert "hr-salary-bands" not in audit
    assert "Band Structure" not in audit


def test_mcp_http_rejects_missing_invalid_and_revoked_keys(configured_mcp):
    with TestClient(mcp_server.app) as client:
        for key in (None, "bad_key", "revoked_key"):
            headers = {} if key is None else {"X-API-Key": key}
            response = client.get("/mcp", headers=headers)
            assert response.status_code == 401
