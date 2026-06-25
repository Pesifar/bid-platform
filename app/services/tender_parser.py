"""规则读标：无 LLM 时从招标文件提取评分表与需求清单"""

from __future__ import annotations

import re
import uuid
from typing import Any, Dict, List, Optional, Tuple

from app.knowledge.parser import DocumentParser, ParsedDocument, ParsedTable


# 章节标题 → 评分大类
SECTION_HINTS: List[Tuple[str, List[str]]] = [
    ("资格", ["资格要求", "资格条件", "投标人资格", "资格项"]),
    ("商务", ["商务", "商务评分", "商务资质", "财务状况", "资质证书"]),
    ("技术", ["技术", "技术评分", "技术方案", "服务方案", "服务承诺"]),
    ("案例", ["案例", "业绩", "项目经验", "合同案例", "类似项目"]),
    ("人员", ["人员", "团队", "项目经理", "驻场人员", "人员配置"]),
]

# 行内关键词 → 章节
LINE_SECTION_RULES: List[Tuple[str, List[str]]] = [
    ("资格", ["注册资本", "营业执照", "资质", "认证", "ISO", "CMMI", "纳税", "社保"]),
    ("商务", ["财务", "报表", "审计", "商务"]),
    ("技术", ["技术方案", "运维", "SLA", "服务承诺", "安全保障", "等保"]),
    ("案例", ["案例", "业绩", "合同", "同类项目", "验收"]),
    ("人员", ["项目经理", "工程师", "驻场", "人员", "团队"]),
]

SCORE_PATTERN = re.compile(
    r"^(.+?)(\d+(?:\.\d+)?)分\.?$"
)
DEPOSIT_PATTERN = re.compile(
    r"(保证金|履约金|投标保证金)[：:为]?\s*([0-9,.]+)\s*(万|万元|元)?"
)
THRESHOLD_PATTERN = re.compile(
    r"(合格分|及格分|最低分|投标门槛)[：:为]?\s*(\d+(?:\.\d+)?)\s*分?"
)


HEADER_ONLY = re.compile(r"^(评分标准|资格要求|人员要求|商务要求|技术要求|投标人资格|评分表)$")


class RuleBasedTenderParser:
    """基于标题层级 + 正则的招标文件解析（P1 默认可用）"""

    def __init__(self):
        self.doc_parser = DocumentParser()

    def parse_bytes(self, data: bytes, filename: str) -> dict:
        parsed = self.doc_parser.parse_bytes(data, filename)
        return self.parse_document(parsed, filename)

    def parse_file(self, path: str) -> dict:
        parsed = self.doc_parser.parse_file(path)
        return self.parse_document(parsed, str(path))

    def parse_document(self, doc: ParsedDocument, source: str) -> dict:
        text = doc.full_text
        current_section = "技术"
        requirements: List[dict] = []
        template_structure = [s.heading for s in doc.sections if s.heading]

        # 1) 按文档章节提取
        for section in doc.sections:
            sec_name = self._detect_section(section.heading)
            if sec_name:
                current_section = sec_name
            requirements.extend(
                self._extract_from_block(section.heading, section.content, current_section)
            )

        # 2) 全文提取所有「XX分」评分项
        requirements.extend(self._extract_scored_items(text))

        # 3) 全文兜底：资格/要求类句子
        requirements.extend(self._extract_qualification_lines(text))

        # 4) 表格精确提取（结构化优先）
        requirements.extend(self._extract_from_tables(doc.tables))

        # 5) 去重合并
        requirements = self._dedupe_requirements(requirements)

        max_score = sum(float(r["score"] or 0) for r in requirements) or 100.0
        pass_threshold = self._extract_threshold(text, max_score)
        deposit_info = self._extract_deposit(text)

        return {
            "requirements": requirements,
            "template_structure": template_structure[:30],
            "deposit_info": deposit_info,
            "max_score": max_score,
            "pass_threshold": pass_threshold,
            "source_filename": source,
            "parse_mode": "rule",
            "summary": self._build_summary(requirements, max_score, pass_threshold),
        }

    def _is_score_only_line(self, line: str) -> bool:
        if "分" not in line:
            return False
        segments = [s.strip().rstrip("。") for s in re.split(r"[，,]", line) if s.strip()]
        if not segments:
            return False
        return all(SCORE_PATTERN.match(seg) for seg in segments)

    def _detect_section(self, heading: str) -> Optional[str]:
        for section, hints in SECTION_HINTS:
            if any(h in heading for h in hints):
                return section
        return None

    def _title_section(self, title: str, default: str) -> str:
        mapping = [
            ("技术", ["技术方案", "服务承诺", "运维", "SLA"]),
            ("商务", ["商务", "资质", "财务", "纳税"]),
            ("案例", ["案例", "业绩"]),
            ("资格", ["注册资本", "认证", "ISO", "CMMI"]),
            ("技术", ["人员", "项目经理", "工程师", "驻场"]),
        ]
        for section, keys in mapping:
            if any(k in title for k in keys):
                return section
        return default

    def _detect_line_section(self, line: str, default: str) -> str:
        for section, hints in LINE_SECTION_RULES:
            if any(h in line for h in hints):
                return section
        for section, hints in SECTION_HINTS:
            if any(h in line for h in hints):
                return section
        return default

    def _extract_scored_items(self, text: str) -> List[dict]:
        items: List[dict] = []
        for line in text.split("\n"):
            line = line.strip().rstrip("。")
            if not line or HEADER_ONLY.match(line) or "分" not in line:
                continue
            for seg in re.split(r"[，,]", line):
                seg = seg.strip().rstrip("。")
                m = SCORE_PATTERN.match(seg)
                if not m:
                    continue
                title = m.group(1).strip()
                score = float(m.group(2))
                if score <= 0 or score > 100:
                    continue
                section = self._detect_line_section(title, "技术")
                section = self._title_section(title, section)
                items.append(self._make_req(title, seg, section, score))
        return items

    def _find_score_column(self, header: List[str]) -> Optional[int]:
        # 价值列关键词按优先级匹配；'评分项'/'评分标准' 等是标题列，需排除，
        # 否则含「评分」的标题列会被误判为分值列。
        value_keys = ("分值", "分数", "得分", "评分")
        exclude = ("评分项", "评分标准", "评分细则", "评分因素", "评分内容")
        for key in value_keys:
            for idx, cell in enumerate(header):
                if any(x in cell for x in exclude):
                    continue
                if key in cell:
                    return idx
        return None

    def _extract_from_tables(self, tables: List["ParsedTable"]) -> List[dict]:
        items: List[dict] = []
        for table in tables:
            rows = table.rows
            if len(rows) < 2:
                continue
            header = rows[0]
            score_col = self._find_score_column(header)
            for row in rows[1:]:
                if not any(c.strip() for c in row):
                    continue
                title = row[0].strip()
                if not title or len(title) < 2:
                    continue
                score = None
                if score_col is not None and score_col < len(row):
                    m = re.search(r"\d+(?:\.\d+)?", row[score_col])
                    if m:
                        score = float(m.group())
                row_text = " ".join(row)
                mandatory = any(k in row_text for k in ("否决", "废标", "必须", "★", "*"))
                section = self._detect_line_section(title, "技术")
                section = self._title_section(title, section)
                items.append(
                    self._make_req(
                        title[:60], row_text, section, score, mandatory=mandatory
                    )
                )
        return items

    def _extract_qualification_lines(self, text: str) -> List[dict]:
        items: List[dict] = []
        current_section = "资格"
        for line in text.split("\n"):
            line = line.strip()
            if not line:
                continue
            sec = self._detect_section(line) if len(line) <= 12 else None
            if sec:
                current_section = sec
                continue
            if HEADER_ONLY.match(line):
                current_section = self._detect_section(line) or current_section
                continue
            if self._is_score_only_line(line):
                continue
            if any(
                k in line
                for k in ("不少于", "须具备", "应具有", "提供", "必须", "具备", "具有")
            ):
                # 拆分顿号/逗号分隔的并列资格要求
                parts = re.split(r"[，,；;]", line)
                for part in parts:
                    part = part.strip()
                    if len(part) < 6:
                        continue
                    sec = self._detect_line_section(part, current_section)
                    items.append(
                        self._make_req(part[:40], part, sec, None, mandatory=True)
                    )
        return items

    def _extract_from_block(self, heading: str, content: str, default_section: str) -> List[dict]:
        if HEADER_ONLY.match(heading.strip()):
            return []
        items: List[dict] = []
        section = self._detect_section(heading) or default_section

        for line in content.split("\n"):
            line = line.strip()
            if not line or len(line) < 4 or HEADER_ONLY.match(line):
                continue

            line_section = self._detect_line_section(line, section)

            for m in re.finditer(r"(\d+(?:\.\d+)?)分", line):
                pass  # skip scored lines in block extractor
            for seg in re.split(r"[，,]", line):
                seg = seg.strip().rstrip("。")
                m = SCORE_PATTERN.match(seg)
                if not m:
                    continue
                title = m.group(1).strip()
                score = float(m.group(2))
                if score <= 0 or score > 100:
                    continue
                items.append(self._make_req(title, seg, line_section, score))

        return items

    def _make_req(
        self,
        heading: str,
        line: str,
        section: str,
        score: Optional[float],
        mandatory: bool = False,
    ) -> dict:
        title = heading if heading not in ("全文", "正文") else line[:40]
        if score is not None:
            title = heading[:60] if heading else line[:60]

        return {
            "id": f"req-{uuid.uuid4().hex[:8]}",
            "section": self._normalize_section(section),
            "title": title,
            "description": line,
            "score": score,
            "is_mandatory": mandatory,
            "template_slot": None,
        }

    def _normalize_section(self, section: str) -> str:
        mapping = {
            "人员": "技术",
            "案例": "商务",
        }
        return mapping.get(section, section)

    def _dedupe_requirements(self, items: List[dict]) -> List[dict]:
        seen = set()
        result = []
        for item in items:
            key = (item["title"][:30], item.get("description", "")[:50])
            if key in seen:
                continue
            seen.add(key)
            result.append(item)
        return result

    def _extract_threshold(self, text: str, max_score: float) -> float:
        m = THRESHOLD_PATTERN.search(text)
        if m:
            return float(m.group(2))
        return round(max_score * 0.6, 1)

    def _extract_deposit(self, text: str) -> Dict[str, Any]:
        info: Dict[str, Any] = {}
        for m in DEPOSIT_PATTERN.finditer(text):
            key = m.group(1)
            amount = m.group(2)
            unit = m.group(3) or "元"
            info[key] = f"{amount}{unit}"
        return info

    def _build_summary(
        self, requirements: List[dict], max_score: float, pass_threshold: float
    ) -> dict:
        by_section: Dict[str, float] = {}
        for r in requirements:
            sec = r["section"]
            by_section[sec] = by_section.get(sec, 0) + float(r.get("score") or 0)
        return {
            "requirement_count": len(requirements),
            "max_score": max_score,
            "pass_threshold": pass_threshold,
            "sections": by_section,
        }
