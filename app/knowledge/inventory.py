"""素材盘点：扫描目录、识别类别、生成入库计划"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
SUPPORTED_EXT = {".docx", ".doc", ".pdf", *IMAGE_EXT}

# 目录名 → (category, domain)
FOLDER_RULES: dict[str, tuple[str, str]] = {
    "materials": ("material", "general"),
    "material": ("material", "general"),
    "素材": ("material", "general"),
    "资质": ("material", "general"),
    "财务": ("material", "general"),
    "solutions": ("solution", "general"),
    "solution": ("solution", "general"),
    "方案": ("solution", "general"),
    "cases": ("case", "general"),
    "case": ("case", "general"),
    "案例": ("case", "general"),
    "合同": ("case", "general"),
    "energy": ("solution", "energy"),
    "能源": ("solution", "energy"),
    "images": ("image", "general"),
    "图片": ("image", "general"),
    "manufacturing": ("solution", "manufacturing"),
    "制造": ("solution", "manufacturing"),
    "government": ("solution", "government"),
    "政务": ("solution", "government"),
}

# 文件名关键词 → category
FILENAME_CATEGORY_HINTS: list[tuple[str, str]] = [
    ("招标", "tender"),
    ("投标", "bid"),
    ("评分", "scoring"),
    ("营业执照", "material"),
    ("财务", "material"),
    ("纳税", "material"),
    ("社保", "material"),
    ("资质", "material"),
    ("方案", "solution"),
    ("合同", "case"),
    ("案例", "case"),
]


@dataclass
class InventoryItem:
    path: str
    filename: str
    category: str
    domain: str
    doc_role: str = "asset"  # asset | tender | bid | scoring


@dataclass
class InventoryReport:
    root_path: str
    total_files: int = 0
    items: list[InventoryItem] = field(default_factory=list)
    by_category: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "root_path": self.root_path,
            "total_files": self.total_files,
            "by_category": self.by_category,
            "items": [
                {
                    "path": i.path,
                    "filename": i.filename,
                    "category": i.category,
                    "domain": i.domain,
                    "doc_role": i.doc_role,
                }
                for i in self.items
            ],
        }


class InventoryScanner:
    def scan(self, root_path: str | Path) -> InventoryReport:
        root = Path(root_path).resolve()
        if not root.exists():
            raise FileNotFoundError(f"目录不存在: {root}")

        report = InventoryReport(root_path=str(root))
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in SUPPORTED_EXT:
                continue
            item = self._classify(path, root)
            report.items.append(item)
            report.by_category[item.category] = report.by_category.get(item.category, 0) + 1

        report.total_files = len(report.items)
        return report

    def _classify(self, path: Path, root: Path) -> InventoryItem:
        rel_parts = [p.lower() for p in path.relative_to(root).parts[:-1]]
        domain = "general"
        category = "material"
        doc_role = "asset"

        for part in rel_parts:
            if part in FOLDER_RULES:
                category, domain = FOLDER_RULES[part]
            elif part in ("energy", "finance", "manufacturing", "能源", "金融", "制造"):
                domain = {"能源": "energy", "金融": "finance", "制造": "manufacturing"}.get(
                    part, part
                )

        name = path.name
        for hint, hinted_cat in FILENAME_CATEGORY_HINTS:
            if hint in name:
                if hinted_cat in ("tender", "bid", "scoring"):
                    doc_role = hinted_cat
                else:
                    category = hinted_cat
                break

        return InventoryItem(
            path=str(path),
            filename=name,
            category=category,
            domain=domain,
            doc_role=doc_role,
        )
