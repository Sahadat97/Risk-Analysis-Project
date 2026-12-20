"""Keyword search (BM25), embedding search, and their combination."""
from __future__ import annotations


import numpy as np
from sklearn.feature_extraction.text import CountVectorizer


class Bm25:
    """Standard BM25 over a sparse word-count matrix."""

    def __init__(self, texts, k1: float = 1.5, b: float = 0.75):
        self.vec = CountVectorizer(token_pattern=r"(?u)\b\w+\b", stop_words="english", dtype=np.float32)
        tf = self.vec.fit_transform(texts).tocsr()
        n, length = tf.shape[0], np.asarray(tf.sum(axis=1)).ravel()
        df = np.bincount(tf.indices, minlength=tf.shape[1])
        idf = np.log(1 + (n - df + 0.5) / (df + 0.5))
        norm = k1 * (1 - b + b * length / length.mean())
        row = np.repeat(np.arange(n), np.diff(tf.indptr))
        tf.data = (idf[tf.indices] * tf.data * (k1 + 1) / (tf.data + norm[row])).astype(np.float32)
        self.weights = tf.tocsc()

    def search(self, query: str, k: int) -> list[int]:
        cols = self.vec.transform([query]).indices
        if not len(cols):
            return []
        scores = np.asarray(self.weights[:, cols].sum(axis=1)).ravel()
        top = np.argsort(-scores, kind="stable")[:k]
        return [int(i) for i in top if scores[i] > 0]


def rrf(rankings: list[list[int]], k: int) -> list[int]:
    """Reciprocal rank fusion: a document scores 1/(k + rank) in each list it appears in."""
    score: dict[int, float] = {}
    for ranking in rankings:
        for rank, doc in enumerate(ranking, 1):
            score[doc] = score.get(doc, 0.0) + 1 / (k + rank)
    return sorted(score, key=lambda d: -score[d])
