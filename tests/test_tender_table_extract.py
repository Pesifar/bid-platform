from app.knowledge.parser import ParsedTable
from app.services.tender_parser import RuleBasedTenderParser


def test_extract_from_tables_reads_score_and_mandatory():
    parser = RuleBasedTenderParser()
    table = ParsedTable(
        rows=[
            ["评分项", "分值", "说明"],
            ["近三年类似项目业绩", "8", "提供合同"],
            ["未提供营业执照", "0", "否决项"],
        ]
    )
    reqs = parser._extract_from_tables([table])

    titles = {r["title"]: r for r in reqs}
    assert "近三年类似项目业绩" in titles
    assert titles["近三年类似项目业绩"]["score"] == 8.0
    # 含「否决」→ 标记 mandatory
    assert titles["未提供营业执照"]["is_mandatory"] is True
