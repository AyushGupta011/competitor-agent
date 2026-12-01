from __future__ import annotations

import hashlib
from dataclasses import dataclass
from uuid import UUID

from signal_stack.domain.ports import EmbedderPort, SnapshotRepositoryPort


def compute_content_hash(text: str) -> str:
    normalized = " ".join(text.split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class DedupDecision:
    is_duplicate: bool
    stage: str  # "unique" | "canonical_url" | "content_hash" | "embedding_similarity"
    embedding: list[float] | None = None
    matched_snapshot_id: UUID | None = None
    similarity: float | None = None


class SnapshotDedupService:
    """Enforces 3-stage deduplication: canonical URL -> content hash -> pgvector similarity."""

    def __init__(
        self,
        snapshot_repo: SnapshotRepositoryPort,
        embedder: EmbedderPort,
        similarity_threshold: float = 0.92,
    ) -> None:
        self._snapshot_repo = snapshot_repo
        self._embedder = embedder
        self._threshold = similarity_threshold

    async def check(
        self,
        company_id: UUID,
        canonical_url: str,
        text: str,
    ) -> tuple[str, DedupDecision]:
        content_hash = compute_content_hash(text)

        # Stage 1: Canonical URL + content hash
        if await self._snapshot_repo.exists_by_canonical_and_hash(
            company_id, canonical_url, content_hash
        ):
            return content_hash, DedupDecision(is_duplicate=True, stage="canonical_url")

        # Stage 2: Exact content hash across any URL for this company
        if await self._snapshot_repo.exists_by_content_hash(company_id, content_hash):
            return content_hash, DedupDecision(is_duplicate=True, stage="content_hash")

        # Stage 3: Embedding similarity via pgvector (against other URLs)
        embedding = self._embedder.embed(text)
        match = await self._snapshot_repo.find_similar_by_embedding(
            company_id, embedding, min_similarity=self._threshold
        )
        if match is not None:
            matched_snap, sim = match
            if matched_snap.canonical_url != canonical_url:
                return content_hash, DedupDecision(
                    is_duplicate=True,
                    stage="embedding_similarity",
                    embedding=embedding,
                    matched_snapshot_id=matched_snap.id,
                    similarity=sim,
                )

        return content_hash, DedupDecision(
            is_duplicate=False,
            stage="unique",
            embedding=embedding,
        )
