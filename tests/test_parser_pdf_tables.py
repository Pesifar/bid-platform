from app.knowledge.parser import DocumentParser, ParsedTable


def test_page_is_scanned_threshold():
    parser = DocumentParser()
    assert parser._page_is_scanned("") is True
    assert parser._page_is_scanned("少量") is True
    assert parser._page_is_scanned("这是一段足够长的正文内容用于判定非扫描页面状态") is False


def test_extract_pdf_tables_maps_find_tables(monkeypatch):
    parser = DocumentParser()

    class FakeTable:
        def extract(self):
            return [["评分项", "分值"], ["业绩", "8分"]]

    class FakeFinder:
        tables = [FakeTable()]

    class FakePage:
        def find_tables(self):
            return FakeFinder()

    tables = parser._extract_pdf_tables(FakePage(), page_no=1)
    assert len(tables) == 1
    assert isinstance(tables[0], ParsedTable)
    assert tables[0].rows[1] == ["业绩", "8分"]
    assert tables[0].source == "pdf"
    assert tables[0].page == 1
