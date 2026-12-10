from __future__ import annotations

from app.auth import AuthenticationError, can_access, resolve_api_key
from app.tool_services import get_visible_section


def test_authentication_maps_key_to_team_not_claim(settings):
    principal = resolve_api_key("finance_key", settings)
    assert principal.team == "finance"
    assert not can_access(principal.team, "hr")
    assert can_access(principal.team, "all")


def test_missing_invalid_and_revoked_keys_are_indistinguishable(settings):
    for key in (None, "bad_key", "revoked_key"):
        try:
            resolve_api_key(key, settings)
        except AuthenticationError:
            pass
        else:
            raise AssertionError("Invalid key was accepted")


async def test_restricted_and_nonexistent_sections_share_generic_result(indexed_knowledge):
    restricted = get_visible_section(
        indexed_knowledge, "finance", "hr-salary-bands", "Band Structure"
    )
    missing = get_visible_section(
        indexed_knowledge, "finance", "made-up-document", "Band Structure"
    )
    assert restricted is None
    assert missing is None


async def test_cross_team_search_never_returns_restricted_chunk(indexed_knowledge):
    results = await indexed_knowledge.search("salary bands Band C", "finance")
    assert results == []


async def test_public_handbook_cross_references_do_not_leak_restricted_facts(indexed_knowledge):
    salary = await indexed_knowledge.search("What is the salary range for Band C?", "general")
    leave = await indexed_knowledge.search(
        "How many days of annual leave do employees get?", "general"
    )
    meal = await indexed_knowledge.search("What is the daily meal allowance?", "hr")
    assert salary == []
    assert leave == []
    assert meal == []
    assert await indexed_knowledge.search("How many annual leave days?", "hr")
    assert await indexed_knowledge.search("International meal allowance", "finance")
