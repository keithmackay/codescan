"""Shared contracts and normalized records for hosted integrations."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Literal, Protocol

IntegrationState = Literal["completed", "partial", "skipped", "failed"]


@dataclass(frozen=True)
class IntegrationConfig:
    """Explicit target and time window; credentials are resolved separately."""

    target: str
    since: datetime | None = None
    until: datetime | None = None


@dataclass(frozen=True)
class IntegrationCapabilities:
    provider: str
    product: str
    pull_requests: bool = False
    reviews: bool = False
    issues: bool = False
    ci_metadata: bool = False
    read_only: bool = True
    credential_env: str | None = None


@dataclass(frozen=True)
class HostedEvidence:
    kind: str
    identifier: str
    state: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    reviewers: tuple[str, ...] = ()
    review_states: tuple[str, ...] = ()
    last_reviewed_at: str | None = None
    detail: str | None = None


@dataclass(frozen=True)
class IntegrationResult:
    provider: str
    target: str
    status: IntegrationState
    capabilities: IntegrationCapabilities
    evidence: list[HostedEvidence] = field(default_factory=list)
    message: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class HostedAdapter(Protocol):
    """Minimal read-only adapter contract."""

    capabilities: IntegrationCapabilities

    def collect(self, config: IntegrationConfig, token: str | None) -> IntegrationResult: ...
