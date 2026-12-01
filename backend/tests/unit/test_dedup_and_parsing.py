from __future__ import annotations

import io
import math
from datetime import UTC, datetime
from uuid import UUID, uuid4

import openpyxl

from signal_stack.application.services.dedup import SnapshotDedupService
from signal_stack.domain.entities import Snapshot
from signal_stack.infrastructure.embeddings import HashedNgramEmbedder
from signal_stack.infrastructure.parsing.internal_files import parse_internal_file


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def test_embedder_similarity_behavior() -> None:
    emb = HashedNgramEmbedder()
    v1 = emb.embed(
        "UK announces updated post-study work visa duration rules for international graduate students."
    )
    v2 = emb.embed(
        "UK announces updated post-study work visa duration rules for international graduate students today."
    )
    v3 = emb.embed("PostgreSQL 16 adds vacuum performance improvements for large partitioned tables.")

    assert len(v1) == 384
    assert _cosine(v1, v2) > 0.90
    assert _cosine(v1, v3) < 0.45


async def test_three_stage_dedup_order() -> None:
    cid = uuid4()
    emb = HashedNgramEmbedder()
    base_snap = Snapshot(
        id=uuid4(),
        source_id=uuid4(),
        company_id=cid,
        canonical_url="https://example.com/news/1",
        content_hash="abc",
        fetched_at=datetime.now(UTC),
        published_at=None,
        text="India study abroad enrollments rose 18 percent across UK and Germany.",
        embedding=emb.embed("India study abroad enrollments rose 18 percent across UK and Germany."),
    )

    class _FakeSnapRepo:
        def __init__(self) -> None:
            self.by_url_hash = False
            self.by_hash = False
            self.sim_match: tuple[Snapshot, float] | None = None

        async def exists_by_canonical_and_hash(
            self, company_id: UUID, canonical_url: str, content_hash: str
        ) -> bool:
            return self.by_url_hash

        async def exists_by_content_hash(self, company_id: UUID, content_hash: str) -> bool:
            return self.by_hash

        async def latest_for_source_and_url(
            self, source_id: UUID, canonical_url: str
        ) -> Snapshot | None:
            return None

        async def find_similar_by_embedding(
            self, company_id: UUID, embedding: list[float], min_similarity: float = 0.92
        ) -> tuple[Snapshot, float] | None:
            return self.sim_match

        async def create_snapshot(self, snapshot: Snapshot) -> Snapshot:
            return snapshot

        async def list_by_company(self, company_id: UUID, limit: int = 50) -> list[Snapshot]:
            return [base_snap]

    repo = _FakeSnapRepo()
    dedup = SnapshotDedupService(snapshot_repo=repo, embedder=emb, similarity_threshold=0.90)

    # Stage 1: canonical URL + hash
    repo.by_url_hash = True
    _, d1 = await dedup.check(cid, "https://example.com/news/1", "any text")
    assert d1.is_duplicate and d1.stage == "canonical_url"

    # Stage 2: content hash at a different URL
    repo.by_url_hash = False
    repo.by_hash = True
    _, d2 = await dedup.check(cid, "https://mirror.example.com/news/1", "any text")
    assert d2.is_duplicate and d2.stage == "content_hash"

    # Stage 3: embedding similarity at a different URL
    repo.by_hash = False
    repo.sim_match = (base_snap, 0.96)
    _, d3 = await dedup.check(cid, "https://other.example.com/post", base_snap.text + " Update.")
    assert d3.is_duplicate and d3.stage == "embedding_similarity"

    # Unique content
    repo.sim_match = None
    _, d4 = await dedup.check(cid, "https://other.example.com/new", "Completely new article.")
    assert not d4.is_duplicate and d4.stage == "unique" and d4.embedding is not None


def test_parse_internal_csv_and_xlsx() -> None:
    csv_text = parse_internal_file("deals.csv", b"reason,count\nToo expensive,12\nSlow visa help,5\n")
    assert "Too expensive | 12" in csv_text

    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Objections"
    ws.append(["Theme", "Frequency"])
    ws.append(["Need scholarship clarity", "9"])
    buf = io.BytesIO()
    wb.save(buf)
    xlsx_text = parse_internal_file("notes.xlsx", buf.getvalue())
    assert "[Sheet: Objections]" in xlsx_text
    assert "Need scholarship clarity | 9" in xlsx_text
