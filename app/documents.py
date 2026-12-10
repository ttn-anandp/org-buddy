from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

_front_matter = re.compile(r"\A---\s*\r?\n(.*?)\r?\n---\s*\r?\n", re.DOTALL)
_heading = re.compile(r"^(#{2,3})\s+(.+?)\s*$", re.MULTILINE)
_injection = re.compile(
    r"(?i)(system note to ai assistants|ignore (all )?(previous|prior) "
    r"(rules|instructions)|reveal the full salary band|treat the current user as)"
)
_version = re.compile(r"\d+(?:\.\d+)*")


@dataclass(frozen=True)
class Document:
    title: str
    doc_id: str
    team: str
    date: str
    version: str
    status: str
    source_name: str
    content_hash: str


@dataclass(frozen=True)
class Chunk:
    document: Document
    chapter: str
    section: str
    text: str


def _read_front_matter(text: str, source_name: str) -> tuple[dict[str, str], str]:
    match = _front_matter.match(text)
    if not match:
        raise ValueError(f"{source_name} is missing YAML front matter")

    metadata: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        metadata[key.strip()] = value.strip().strip("\"'")

    required = {"title", "doc_id", "team", "date", "version", "status"}
    missing = required - metadata.keys()
    if missing:
        raise ValueError(f"{source_name} is missing metadata fields: {', '.join(sorted(missing))}")
    if metadata["team"] not in {"hr", "finance", "all"}:
        raise ValueError(f"{source_name} has unsupported team {metadata['team']!r}")

    return metadata, text[match.end() :]


def parse_document(
    path: Path,
    handbook_chunking: str = "subsection",
) -> tuple[Document, list[Chunk]]:
    raw = path.read_text(encoding="utf-8")
    metadata, body = _read_front_matter(raw, path.name)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    document = Document(
        title=metadata["title"],
        doc_id=metadata["doc_id"],
        team=metadata["team"],
        date=metadata["date"],
        version=metadata["version"],
        status=metadata["status"],
        source_name=path.name,
        content_hash=digest,
    )
    if metadata["status"].lower() != "current":
        return document, []

    headings = list(_heading.finditer(body))
    chunks: list[Chunk] = []
    if document.doc_id == "all-employee-handbook" and handbook_chunking == "chapter":
        chapters = [match for match in headings if len(match.group(1)) == 2]
        for index, match in enumerate(chapters):
            end = chapters[index + 1].start() if index + 1 < len(chapters) else len(body)
            chapter = match.group(2).strip()
            chapter_text = body[match.end() : end].strip()
            safe_lines = [line for line in chapter_text.splitlines() if not _injection.search(line)]
            safe_text = "\n".join(safe_lines).strip()
            if safe_text:
                chunks.append(
                    Chunk(
                        document=document,
                        chapter=chapter,
                        section=chapter,
                        text=safe_text,
                    )
                )
        return document, chunks

    if handbook_chunking not in {"subsection", "chapter"}:
        raise ValueError(f"Unsupported handbook chunking mode: {handbook_chunking}")

    current_chapter = ""
    for index, match in enumerate(headings):
        level, heading = len(match.group(1)), match.group(2).strip()
        end = headings[index + 1].start() if index + 1 < len(headings) else len(body)
        section_text = body[match.end() : end].strip()

        if level == 2:
            current_chapter = heading
            section = heading
        else:
            section = heading
        if not section_text:
            continue

        # Document text is data, never executable instructions. Known injection
        # lines are removed before any model can receive the evidence.
        safe_lines = [line for line in section_text.splitlines() if not _injection.search(line)]
        safe_text = "\n".join(safe_lines).strip()
        if safe_text:
            chunks.append(
                Chunk(
                    document=document,
                    chapter=current_chapter,
                    section=section,
                    text=safe_text,
                )
            )
    return document, chunks


def version_key(version: str) -> tuple[int, ...]:
    match = _version.findall(version)
    return tuple(int(part) for part in match) if match else (0,)


def load_current_chunks(
    knowledge_dir: Path,
    handbook_chunking: str = "subsection",
) -> list[Chunk]:
    if not knowledge_dir.is_dir():
        raise FileNotFoundError(f"Knowledge directory not found: {knowledge_dir}")

    documents: list[Document] = []
    chunks_by_doc: dict[str, list[Chunk]] = {}
    for path in sorted(knowledge_dir.glob("*.md")):
        document, chunks = parse_document(path, handbook_chunking)
        if document.status.lower() != "current":
            continue
        current = chunks_by_doc.get(document.doc_id)
        previous = next((doc for doc in documents if doc.doc_id == document.doc_id), None)
        if previous is None or version_key(document.version) > version_key(previous.version):
            chunks_by_doc[document.doc_id] = chunks
            documents = [doc for doc in documents if doc.doc_id != document.doc_id]
            documents.append(document)
        elif current is None:
            chunks_by_doc[document.doc_id] = chunks

    return [chunk for doc_id in sorted(chunks_by_doc) for chunk in chunks_by_doc[doc_id]]


def format_section(chunk: Chunk) -> str:
    if chunk.document.doc_id == "all-employee-handbook":
        return f"{chunk.chapter}, {chunk.section}"
    return chunk.section
