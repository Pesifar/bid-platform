"""本地 Embedding：P0 默认方案，无需 OpenAI Key"""

from __future__ import annotations

import hashlib
import math
import re
from functools import lru_cache


class LocalEmbedder:
    """基于字符 n-gram 的轻量向量器，零外部依赖即可运行 P0"""

    def __init__(self, dim: int = 384):
        self.dim = dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]

    def _embed_one(self, text: str) -> list[float]:
        tokens = self._tokenize(text)
        vec = [0.0] * self.dim
        if not tokens:
            return vec
        for token in tokens:
            h = int(hashlib.md5(token.encode("utf-8")).hexdigest(), 16)
            idx = h % self.dim
            sign = 1.0 if (h >> 1) % 2 == 0 else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def _tokenize(self, text: str) -> list[str]:
        text = text.lower()
        chars = re.findall(r"[\u4e00-\u9fff]", text)
        words = re.findall(r"[a-z0-9]{2,}", text)
        ngrams: list[str] = []
        for i in range(len(chars) - 1):
            ngrams.append(chars[i] + chars[i + 1])
        ngrams.extend(chars)
        ngrams.extend(words)
        return ngrams


@lru_cache
def get_local_embedder(dim: int = 384) -> LocalEmbedder:
    return LocalEmbedder(dim=dim)
