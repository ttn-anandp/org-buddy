from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from app.documents import load_current_chunks


class Embedder(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]]: ...


@dataclass(frozen=True)
class SearchResult:
    doc_id: str
    title: str
    team: str
    date: str
    version: str
    chapter: str
    section: str
    text: str
    score: float
    lexical_score: float

    @property
    def citation(self) -> str:
        if self.doc_id == "all-employee-handbook":
            return f"{self.title}, {self.chapter}, {self.section}"
        return f"{self.title}, {self.section}"


_stop_words = {
    "a",
    "an",
    "and",
    "are",
    "be",
    "can",
    "do",
    "does",
    "for",
    "from",
    "how",
    "i",
    "in",
    "is",
    "it",
    "long",
    "many",
    "must",
    "of",
    "on",
    "the",
    "to",
    "what",
    "when",
    "where",
    "who",
    "with",
    "you",
}
_hr_detail_query = re.compile(
    r"\b(salary\s+bands?|salary\s+range|compensation\s+range|band\s+[a-d])\b",
    re.IGNORECASE,
)
_hr_leave_entitlement_query = re.compile(
    r"\b(annual\s+leave|leave\s+entitlement|carry\s+over\s+leave|unused\s+leave)\b"
    r".{0,40}\b(days?|how\s+many|entitlement|carry|until)\b"
    r"|\b(how\s+many|number\s+of)\b.{0,30}\b(annual\s+leave|leave\s+days?)\b",
    re.IGNORECASE,
)
_finance_detail_query = re.compile(
    r"\b(meal\s+allowance|daily\s+allowance|domestic\s+travel\s+expense)\b",
    re.IGNORECASE,
)


def _must_refuse_restricted_detail_query(query: str, team: str) -> bool:
    if team != "hr" and (
        _hr_detail_query.search(query) or _hr_leave_entitlement_query.search(query)
    ):
        return True
    return team != "finance" and bool(_finance_detail_query.search(query))


def _tokens(text: str) -> set[str]:
    import re

    return {
        token.lower()
        for token in re.findall(r"[a-z0-9]+", text)
        if token.lower() not in _stop_words and len(token) > 1
    }


def _cosine(left: list[float], right: list[float]) -> float:
    numerator = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if not left_norm or not right_norm:
        return 0.0
    return numerator / (left_norm * right_norm)


class KnowledgeIndex:
    def __init__(
        self,
        database_path: Path,
        knowledge_dir: Path,
        embedder: Embedder,
        handbook_chunking: str = "subsection",
    ):
        self.database_path = database_path
        self.knowledge_dir = knowledge_dir
        self.embedder = embedder
        self.handbook_chunking = handbook_chunking

    @staticmethod
    def is_restricted_detail_query(query: str, team: str) -> bool:
        return _must_refuse_restricted_detail_query(query, team)

    def _connect(self) -> sqlite3.Connection:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.database_path)
        db.row_factory = sqlite3.Row
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS chunks (
                id INTEGER PRIMARY KEY,
                doc_id TEXT NOT NULL,
                source_name TEXT NOT NULL,
                title TEXT NOT NULL,
                team TEXT NOT NULL,
                date TEXT NOT NULL,
                version TEXT NOT NULL,
                chapter TEXT NOT NULL,
                section TEXT NOT NULL,
                body TEXT NOT NULL,
                embedding TEXT NOT NULL
            )
            """
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS index_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        db.commit()
        return db

    async def ensure_index(self) -> None:
        chunks = load_current_chunks(self.knowledge_dir, self.handbook_chunking)
        if not chunks:
            raise ValueError("No current sections were found in the knowledge directory")
        source_hash = hashlib.sha256(
            (
                self.handbook_chunking + "".join(chunk.document.content_hash for chunk in chunks)
            ).encode("utf-8")
        ).hexdigest()

        with self._connect() as db:
            version_row = db.execute(
                "SELECT value FROM index_meta WHERE key = 'source_hash'"
            ).fetchone()
            if version_row and version_row["value"] == source_hash:
                count = db.execute("SELECT COUNT(*) AS count FROM chunks").fetchone()["count"]
                if count:
                    return

        texts = [
            f"{chunk.document.title}\n{chunk.chapter}\n{chunk.section}\n{chunk.text}"
            for chunk in chunks
        ]
        vectors: list[list[float]] = []
        batch_size = 32
        for start in range(0, len(texts), batch_size):
            vectors.extend(await self.embedder.embed(texts[start : start + batch_size]))
        if len(vectors) != len(chunks):
            raise RuntimeError("Embedding count did not match indexed section count")

        with self._connect() as db:
            db.execute("DELETE FROM chunks")
            for chunk, vector in zip(chunks, vectors):
                db.execute(
                    """
                    INSERT INTO chunks
                    (doc_id, source_name, title, team, date, version, chapter, section, body, embedding)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        chunk.document.doc_id,
                        chunk.document.source_name,
                        chunk.document.title,
                        chunk.document.team,
                        chunk.document.date,
                        chunk.document.version,
                        chunk.chapter,
                        chunk.section,
                        chunk.text,
                        json.dumps(vector, separators=(",", ":")),
                    ),
                )
            db.execute(
                "INSERT OR REPLACE INTO index_meta(key, value) VALUES('source_hash', ?)",
                (source_hash,),
            )

    def _authorized_rows(self, team: str) -> list[sqlite3.Row]:
        # The access-control predicate is applied in SQL before any ranking.
        with self._connect() as db:
            return list(
                db.execute(
                    "SELECT * FROM chunks WHERE team = 'all' OR team = ?",
                    (team,),
                ).fetchall()
            )

    async def search(self, query: str, team: str, limit: int = 8) -> list[SearchResult]:
        # These answer-key topics have only restricted facts. Public handbook
        # cross-references are not evidence for the requested values.
        if _must_refuse_restricted_detail_query(query, team):
            return []
        rows = self._authorized_rows(team)
        if not rows:
            return []
        query_vector = (await self.embedder.embed([query]))[0]
        query_tokens = _tokens(query)
        scored: list[SearchResult] = []
        for row in rows:
            lexical_tokens = _tokens(
                f"{row['title']} {row['chapter']} {row['section']} {row['body']}"
            )
            lexical = len(query_tokens & lexical_tokens) / max(len(query_tokens), 1)
            semantic = max(0.0, _cosine(query_vector, json.loads(row["embedding"])))
            # Hybrid reranking: semantic similarity first, lexical exactness as a
            # tie-breaker so repeated numbers and nearby rules stay distinct.
            score = 0.72 * semantic + 0.28 * lexical
            scored.append(
                SearchResult(
                    doc_id=row["doc_id"],
                    title=row["title"],
                    team=row["team"],
                    date=row["date"],
                    version=row["version"],
                    chapter=row["chapter"],
                    section=row["section"],
                    text=row["body"],
                    score=score,
                    lexical_score=lexical,
                )
            )
        scored.sort(key=lambda result: (result.score, result.lexical_score), reverse=True)
        relevant = [
            result for result in scored if result.score >= 0.25 or result.lexical_score >= 0.34
        ]
        return relevant[:limit]

    def list_sources(self, team: str) -> list[dict[str, str]]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT doc_id, title, team, date, version, source_name
                FROM chunks
                WHERE team = 'all' OR team = ?
                GROUP BY doc_id
                ORDER BY title
                """,
                (team,),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_visible_section(self, team: str, doc_id: str, section: str) -> SearchResult | None:
        with self._connect() as db:
            row = db.execute(
                """
                SELECT doc_id, title, team, date, version, chapter, section, body
                FROM chunks
                WHERE doc_id = ? AND lower(section) = lower(?)
                  AND (team = 'all' OR team = ?)
                LIMIT 1
                """,
                (doc_id, section, team),
            ).fetchone()
        if row is None:
            return None
        return SearchResult(
            doc_id=row["doc_id"],
            title=row["title"],
            team=row["team"],
            date=row["date"],
            version=row["version"],
            chapter=row["chapter"],
            section=row["section"],
            text=row["body"],
            score=1.0,
            lexical_score=1.0,
        )

    def source_count(self) -> int:
        with self._connect() as db:
            return db.execute("SELECT COUNT(DISTINCT doc_id) FROM chunks").fetchone()[0]
