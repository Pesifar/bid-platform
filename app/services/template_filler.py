"""招标 Word 模板解析与严格填充"""

from __future__ import annotations

import re
import shutil
from copy import deepcopy
from pathlib import Path
from typing import Dict, List, Optional

from docx import Document
from docxtpl import DocxTemplate

from app.knowledge.parser import DocumentParser


class TemplateFiller:
    """从招标文件提取章节结构，或基于标准模板填充"""

    def __init__(self):
        self.parser = DocumentParser()

    def extract_structure(self, tender_path: str) -> List[str]:
        parsed = self.parser.parse_file(tender_path)
        headings = []
        for section in parsed.sections:
            if section.heading and section.heading not in ("正文", "全文"):
                headings.append(section.heading)
        if not headings:
            headings = self._headings_from_text(parsed.full_text)
        return headings

    def fill_standard_template(
        self,
        template_path: str,
        output_path: str,
        project_name: str,
        module_title: str,
        sections: List,
    ) -> str:
        tpl = DocxTemplate(template_path)
        context = {
            "project_name": project_name,
            "module_title": module_title,
            "sections": [
                {
                    "index": i,
                    "title": s.title,
                    "score": s.score or "",
                    "content": s.content,
                    "satisfied": "是" if s.satisfied else "否",
                }
                for i, s in enumerate(sections, 1)
            ],
        }
        tpl.render(context)
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        tpl.save(output_path)
        return output_path

    def fill_from_tender_template(
        self,
        tender_path: str,
        output_path: str,
        sections: List,
        project_name: str,
    ) -> str:
        """
        以招标文件为结构蓝本：
        复制招标文档 → 在对应章节后追加投标响应内容
        """
        shutil.copy2(tender_path, output_path)
        doc = Document(output_path)

        section_map = {s.title: s for s in sections}
        inserted = set()

        for para in doc.paragraphs:
            text = para.text.strip()
            if not text:
                continue
            matched = self._match_section(text, section_map)
            if matched and matched.title not in inserted:
                inserted.add(matched.title)
                doc.add_paragraph("")
                p = doc.add_paragraph()
                run = p.add_run(f"【投标响应】{matched.title}")
                run.bold = True
                for line in matched.content.split("\n"):
                    if line.strip():
                        doc.add_paragraph(line.strip())

        if not inserted:
            doc.add_page_break()
            doc.add_heading("投标响应文件", level=1)
            for sec in sections:
                doc.add_heading(sec.title, level=2)
                for line in sec.content.split("\n"):
                    if line.strip():
                        doc.add_paragraph(line.strip())

        doc.save(output_path)
        return output_path

    def _headings_from_text(self, text: str) -> List[str]:
        headings = []
        for line in text.split("\n"):
            line = line.strip()
            if re.match(r"^(\d+(\.\d+)*|[一二三四五六七八九十]+)[\s、.．]", line) and len(line) < 60:
                headings.append(line)
            elif line in ("评分标准", "资格要求", "人员要求", "商务要求", "技术要求"):
                headings.append(line)
        return headings[:30]

    def _match_section(self, heading: str, section_map: dict):
        for title, sec in section_map.items():
            if title in heading or heading in title:
                return sec
            if any(k in heading for k in title.split()[:2] if len(k) >= 2):
                return sec
        return None

    def ensure_standard_template(self, template_dir: Path) -> str:
        template_dir.mkdir(parents=True, exist_ok=True)
        path = template_dir / "standard_bid_template.docx"
        if path.exists():
            return str(path)

        doc = Document()
        doc.add_paragraph("{{ project_name }}")
        doc.add_paragraph("{{ module_title }}")
        doc.add_paragraph("{% for s in sections %}")
        doc.add_paragraph("{{ s.index }}. {{ s.title }}（{{ s.score }}分）")
        doc.add_paragraph("{{ s.content }}")
        doc.add_paragraph("{% endfor %}")
        doc.save(str(path))
        return str(path)
