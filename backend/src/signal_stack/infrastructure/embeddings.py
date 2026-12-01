from __future__ import annotations

import hashlib
import math
import re

from signal_stack.domain.ports import EmbedderPort

EMBEDDING_DIM = 384
_TOKEN_RE = re.compile(r"[a-z0-9]{2,}")


class HashedNgramEmbedder(EmbedderPort):
    """Deterministic 384-dim L2-normalized feature-hashed n-gram embedder."""

    def embed(self, text: str) -> list[float]:
        vec = [0.0] * EMBEDDING_DIM
        normalized = " ".join(text.lower().split())
        if not normalized:
            return vec

        tokens = _TOKEN_RE.findall(normalized)
        features: list[tuple[str, float]] = []

        for tok in tokens:
            features.append((f"w:{tok}", 1.0))

        for i in range(len(tokens) - 1):
            features.append((f"b:{tokens[i]}_{tokens[i + 1]}", 1.5))

        compact = normalized[:4000]
        for i in range(max(0, len(compact) - 3)):
            features.append((f"c:{compact[i : i + 4]}", 0.4))

        for feat, weight in features:
            digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "little") % EMBEDDING_DIM
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign * weight

        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0.0:
            vec = [v / norm for v in vec]
        return vec
