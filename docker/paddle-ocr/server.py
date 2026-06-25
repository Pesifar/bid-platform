"""PaddleOCR PP-StructureV3 包装服务：文件 → 归一化结构（text/table）。"""

from __future__ import annotations

import tempfile

from fastapi import FastAPI, UploadFile, File
from paddleocr import PPStructureV3

app = FastAPI(title="paddle-ocr")
# 读标场景只需「版面检测 + 表格识别 + 通用 OCR」。关闭用不到的重型子模型
# （公式 PP-FormulaNet、图表 PP-Chart2Table、印章、文档纠偏 UVDoc、方向分类），
# 否则整套模型加载峰值内存会超过 8GB 触发 OOM(137)。
_pipeline = PPStructureV3(
    use_formula_recognition=False,
    use_chart_recognition=False,
    use_seal_recognition=False,
    use_doc_unwarping=False,
    use_doc_orientation_classify=False,
)


@app.get("/health")
def health():
    return {"status": "ok"}


def _html_to_rows(html: str) -> list[list[str]]:
    import re

    rows: list[list[str]] = []
    for tr in re.findall(r"<tr>(.*?)</tr>", html or "", flags=re.S):
        cells = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, flags=re.S)
        rows.append([re.sub(r"<[^>]+>", "", c).strip() for c in cells])
    return rows


@app.post("/ocr/parse")
async def parse(file: UploadFile = File(...)):
    data = await file.read()
    with tempfile.NamedTemporaryFile(suffix="_" + (file.filename or "in"), delete=True) as tmp:
        tmp.write(data)
        tmp.flush()
        results = _pipeline.predict(tmp.name)

    pages = []
    for page_no, res in enumerate(results, start=1):
        blocks = []
        data_dict = res.json if hasattr(res, "json") else {}
        for item in data_dict.get("parsing_res_list", []) or []:
            label = item.get("block_label") or item.get("label")
            if label == "table":
                html = item.get("block_content") or item.get("html") or ""
                blocks.append({"type": "table", "html": html, "rows": _html_to_rows(html)})
            else:
                text = item.get("block_content") or item.get("text") or ""
                if text:
                    blocks.append({"type": "text", "text": text})
        pages.append({"page": page_no, "blocks": blocks})
    return {"pages": pages}
