import json

import pytest

from app.knowledge.ocr_client import OCRClient, OCRResult


SAMPLE = {
    "pages": [
        {
            "page": 1,
            "blocks": [
                {"type": "text", "text": "招标公告正文"},
                {"type": "table", "html": "<table></table>",
                 "rows": [["评分项", "分值"], ["业绩", "8分"]]},
            ],
        }
    ]
}


class FakeResp:
    status_code = 200

    def json(self):
        return SAMPLE

    def raise_for_status(self):
        pass


def test_ocr_client_parses_contract(monkeypatch, tmp_path):
    calls = {"n": 0}

    def fake_post(url, files=None, timeout=None):
        calls["n"] += 1
        return FakeResp()

    monkeypatch.setattr("app.knowledge.ocr_client.httpx.post", fake_post)
    client = OCRClient(cache_dir=str(tmp_path))

    res = client.parse(b"PDFBYTES", "scan.pdf")
    assert isinstance(res, OCRResult)
    assert res.available is True
    assert "招标公告正文" in res.text
    assert res.tables[0].rows[1] == ["业绩", "8分"]
    assert res.tables[0].source == "ocr"

    # 第二次命中缓存，不再发请求
    client.parse(b"PDFBYTES", "scan.pdf")
    assert calls["n"] == 1


def test_ocr_client_degrades_on_network_error(monkeypatch, tmp_path):
    def boom(url, files=None, timeout=None):
        raise RuntimeError("connection refused")

    monkeypatch.setattr("app.knowledge.ocr_client.httpx.post", boom)
    client = OCRClient(cache_dir=str(tmp_path))

    res = client.parse(b"X", "scan.pdf")
    assert res.available is False
    assert res.text == ""
    assert res.tables == []
