"""知识库 API：盘点、入库、检索、抽检"""

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.bid import (
    ChunkReviewRequest,
    HistoricalIngestRequest,
    IngestRequest,
    IngestStatus,
    KnowledgeStats,
    SearchRequest,
    SearchResult,
)
from app.services.knowledge_pipeline import KnowledgePipeline

router = APIRouter()


@router.get("/stats", response_model=KnowledgeStats)
def knowledge_stats(db: Session = Depends(get_db)):
    pipeline = KnowledgePipeline(db)
    return pipeline.get_stats()


@router.post("/inventory")
def inventory_scan(body: IngestRequest, db: Session = Depends(get_db)):
    """盘点目录：预览文件分类，不入库"""
    pipeline = KnowledgePipeline(db)
    return pipeline.inventory(body.root_path)


@router.post("/ingest", response_model=IngestStatus)
def ingest_documents(
    body: IngestRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """
    知识库入库流水线：
    盘点 → 解析 → 清洗 → 元数据标签 → 切片 → ES/向量/本地索引
    """
    pipeline = KnowledgePipeline(db)
    if body.auto_classify:
        job_id = pipeline.start_ingest(body.root_path, domain=body.domain, auto_classify=True)
    else:
        if not body.category:
            raise HTTPException(400, "请指定 category 或设置 auto_classify=true")
        job_id = pipeline.start_ingest(body.root_path, body.category, body.domain, body.auto_classify)
    background_tasks.add_task(pipeline.run_ingest, job_id)
    return pipeline.get_status(job_id)


@router.post("/ingest-historical", response_model=IngestStatus)
def ingest_historical_bids(
    body: HistoricalIngestRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """批量入库历史标书包（子目录含招标文件/投标文件/评分表）"""
    pipeline = KnowledgePipeline(db)
    job_id = pipeline.ingest_historical_packages(body.root_path)
    background_tasks.add_task(pipeline.run_ingest, job_id)
    return pipeline.get_status(job_id)


@router.get("/ingest/{job_id}", response_model=IngestStatus)
def get_ingest_status(job_id: str, db: Session = Depends(get_db)):
    pipeline = KnowledgePipeline(db)
    return pipeline.get_status(job_id)


@router.post("/search", response_model=list[SearchResult])
def search_knowledge(body: SearchRequest, db: Session = Depends(get_db)):
    """混合检索：素材全文 + 方案向量"""
    pipeline = KnowledgePipeline(db)
    return pipeline.search(
        query=body.query,
        category=body.category,
        domain=body.domain,
        top_k=body.top_k,
    )


@router.get("/review/pending")
def list_pending_review(limit: int = 20, db: Session = Depends(get_db)):
    """人工抽检：待审核切片列表"""
    pipeline = KnowledgePipeline(db)
    return pipeline.list_chunks_for_review(limit=limit)


@router.post("/review/{chunk_id}")
def review_chunk(
    chunk_id: str,
    body: ChunkReviewRequest,
    db: Session = Depends(get_db),
):
    """人工抽检：通过/驳回切片"""
    pipeline = KnowledgePipeline(db)
    try:
        return pipeline.review_chunk(chunk_id, body.approved, body.comment)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
