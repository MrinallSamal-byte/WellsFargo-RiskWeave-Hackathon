"""Pluggable embedder protocol and deterministic TF-IDF word+char embedder (PLAN.md §11.5)."""

from __future__ import annotations

from typing import Protocol, Sequence

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize


class Embedder(Protocol):
    """Protocol for offline or local vector embedders."""

    def embed(self, texts: Sequence[str]) -> np.ndarray: ...


class TfidfEmbedder:
    """Dual word (1-2 gram) + char_wb (3-5 gram) TF-IDF embedder fitted once on fixed corpus."""

    def __init__(self, *, word_weight: float = 0.60, char_weight: float = 0.40) -> None:
        self.word_weight = word_weight
        self.char_weight = char_weight
        self.word_vec = TfidfVectorizer(
            ngram_range=(1, 2),
            sublinear_tf=True,
            min_df=1,
            token_pattern=r"(?u)\b[a-z0-9]{2,}\b",
        )
        self.char_vec = TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=(3, 5),
            sublinear_tf=True,
            min_df=1,
        )
        self._fitted = False

    def fit(self, corpus: Sequence[str]) -> "TfidfEmbedder":
        docs = [c for c in corpus if c.strip()] or ["risk signal"]
        self.word_vec.fit(docs)
        self.char_vec.fit(docs)
        self._fitted = True
        return self

    def embed_split(self, texts: Sequence[str]) -> tuple[np.ndarray, np.ndarray]:
        if not self._fitted:
            raise RuntimeError("TfidfEmbedder must be fitted before calling embed")
        safe = [t if t.strip() else "" for t in texts]
        w_mat = normalize(self.word_vec.transform(safe), norm="l2", copy=False).toarray()
        c_mat = normalize(self.char_vec.transform(safe), norm="l2", copy=False).toarray()
        return w_mat, c_mat

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        w_mat, c_mat = self.embed_split(texts)
        return np.hstack([w_mat * (self.word_weight ** 0.5), c_mat * (self.char_weight ** 0.5)])
