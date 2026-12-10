from __future__ import annotations

import logging
from dataclasses import dataclass

from app.audit import AuditLog
from app.config import Settings
from app.graph import KnowledgeAgent
from app.index import KnowledgeIndex
from app.ollama import OllamaClient


@dataclass
class Services:
    settings: Settings
    ollama: OllamaClient
    index: KnowledgeIndex
    agent: KnowledgeAgent
    audit: AuditLog


def build_services(settings: Settings | None = None) -> Services:
    logging.basicConfig(level=logging.INFO)
    settings = settings or Settings.from_env()
    ollama = OllamaClient(settings)
    index = KnowledgeIndex(settings.database_path, settings.knowledge_dir, ollama)
    return Services(
        settings=settings,
        ollama=ollama,
        index=index,
        agent=KnowledgeAgent(index, ollama),
        audit=AuditLog(
            settings.audit_path,
            tuple(settings.api_keys) + tuple(settings.revoked_keys),
        ),
    )
