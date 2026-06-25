from app.knowledge.parser import ParsedTable, serialize_table


def test_serialize_table_rows_to_pipe_lines():
    t = ParsedTable(rows=[["评分项", "分值"], ["注册资本", "5分"]])
    text = serialize_table(t)
    assert "评分项 | 分值" in text
    assert "注册资本 | 5分" in text


def test_parsed_table_defaults():
    t = ParsedTable(rows=[["a"]])
    assert t.source == "docx"
    assert t.html is None
