"""从招标文件文本自动识别行业领域"""

from __future__ import annotations

import re
from typing import Dict, List, Tuple

DOMAIN_RULES: List[Tuple[str, List[str]]] = [
    ("energy", ["南网", "国网", "能源", "电力", "电网", "光伏", "风电", "发电"]),
    ("finance", ["金融", "银行", "证券", "保险", "数据中心", "银联", "支付"]),
    ("manufacturing", ["制造", "工厂", "生产线", "工业互联网", "MES"]),
    ("government", ["政务", "政府", "公共事业", "智慧城市", "政务云", "云平台"]),
]


class DomainDetector:
    def detect(self, text: str) -> Dict:
        scores: Dict[str, int] = {}
        for domain, keywords in DOMAIN_RULES:
            hits = sum(len(re.findall(kw, text)) for kw in keywords)
            if hits:
                scores[domain] = hits

        if not scores:
            return {"domain": "general", "confidence": 1.0, "candidates": []}

        best = max(scores, key=scores.get)
        total = sum(scores.values()) or 1
        return {
            "domain": best,
            "confidence": round(scores[best] / total, 3),
            "candidates": [
                {"domain": d, "score": s} for d, s in sorted(scores.items(), key=lambda x: -x[1])
            ],
        }
