from __future__ import annotations

from app.index import KnowledgeIndex, SearchResult


def get_visible_section(
    index: KnowledgeIndex,
    team: str,
    doc_id: str,
    section: str,
) -> SearchResult | None:
    return index.get_visible_section(team, doc_id, section)
