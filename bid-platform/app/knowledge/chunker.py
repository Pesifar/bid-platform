"""文档切片：按标题层级 / 语义块切分，避免整篇方案被粗暴拉入"""

from __future__ import annotations

from dataclasses import dataclass

from app.config import get_settings
from app.knowledge.parser import DocumentSection, ParsedDocument

settings = get_settings()


@dataclass
class TextChunk:
    index: int
    heading: str
    content: str
    metadata: dict


class Chunker:
    def __init__(
        self,
        chunk_size: int | None = None,
        chunk_overlap: int | None = None,
    ):
        self.chunk_size = chunk_size or settings.chunk_size
        self.chunk_overlap = chunk_overlap or settings.chunk_overlap

    def chunk_document(self, doc: ParsedDocument, base_meta: dict | None = None) -> list[TextChunk]:
        base_meta = base_meta or {}
        chunks: list[TextChunk] = []
        idx = 0

        if doc.sections:
            for section in doc.sections:
                for piece in self._split_section(section):
                    chunks.append(
                        TextChunk(
                            index=idx,
                            heading=piece["heading"],
                            content=piece["content"],
                            metadata={
                                **base_meta,
                                "heading": piece["heading"],
                                "level": piece["level"],
                            },
                        )
                    )
                    idx += 1
        else:
            for piece in self._split_text(doc.full_text, "全文"):
                chunks.append(
                    TextChunk(
                        index=idx,
                        heading=piece["heading"],
                        content=piece["content"],
                        metadata={**base_meta, "heading": piece["heading"]},
                    )
                )
                idx += 1

        return chunks

    def _split_section(self, section: DocumentSection) -> list[dict]:
        return self._split_text(section.content, section.heading, section.level)

    def _split_text(self, text: str, heading: str, level: int = 1) -> list[dict]:
        if len(text) <= self.chunk_size:
            return [{"heading": heading, "content": text, "level": level}]

        pieces: list[dict] = []
        start = 0
        part = 1
        while start < len(text):
            end = min(start + self.chunk_size, len(text))
            pieces.append(
                {
                    "heading": f"{heading} (part {part})",
                    "content": text[start:end],
                    "level": level,
                }
            )
            if end >= len(text):
                break
            start = end - self.chunk_overlap
            part += 1
        return pieces
