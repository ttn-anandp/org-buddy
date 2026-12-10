from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass

from app.config import Settings


class AuthenticationError(Exception):
    """Raised when an API key is missing, invalid, or revoked."""


@dataclass(frozen=True)
class Principal:
    team: str
    key_id: str


def key_identifier(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()[:16]


def resolve_api_key(raw_key: str | None, settings: Settings) -> Principal:
    if not raw_key:
        raise AuthenticationError

    matched_team: str | None = None
    # Compare against every configured key to avoid leaking which key matched.
    for candidate, team in settings.api_keys.items():
        if secrets.compare_digest(raw_key, candidate):
            matched_team = team

    if matched_team is None or raw_key in settings.revoked_keys:
        raise AuthenticationError
    return Principal(team=matched_team, key_id=key_identifier(raw_key))


def can_access(team: str, document_team: str) -> bool:
    return document_team == "all" or document_team == team
