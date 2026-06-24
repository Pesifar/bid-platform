"""文本清洗：去噪、规范化空白、过滤无效段落"""

from __future__ import annotations

import re


class TextCleaner:
    _NOISE_PATTERNS = [
        re.compile(r"\x0c"),  # 分页符
        re.compile(r"[ \t]+\n"),
        re.compile(r"\n{3,}"),
    ]

    def clean(self, text: str) -> str:
        if not text:
            return ""
        result = text.replace("\r\n", "\n").replace("\r", "\n")
        for pattern in self._NOISE_PATTERNS:
            result = pattern.sub("\n" if "\n" in pattern.pattern else " ", result)
        lines = [line.strip() for line in result.split("\n")]
        lines = [line for line in lines if line and not self._is_page_number(line)]
        return "\n".join(lines).strip()

    def _is_page_number(self, line: str) -> bool:
        return bool(re.fullmatch(r"-?\s*\d+\s*-?", line))
