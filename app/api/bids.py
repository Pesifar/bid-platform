"""标书任务 API：上传 → 读标 → 评分 → 确认 → 生成 → 下载"""

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.bid import (
    BidOutputResponse,
    BidTaskResponse,
    BusinessChecklistResponse,
    BidEvaluationResponse,
    ChapterGenerateRequest,
    ChapterGenerateResponse,
    ComprehensiveReviewResponse,
    ConfirmScoreRequest,
    DuplicateCheckResponse,
    DomainDetectResult,
    EvidenceChainListResponse,
    GenerateBidRequest,
    ModuleOutputInfo,
    OutlineResponse,
    ParseAndScoreRequest,
    RiskReviewResponse,
    ScoreRequest,
    ScoringResult,
    ScoringSummary,
    TenderDiffResponse,
    TenderParseResult,
)
from app.services.bid_orchestrator import BidOrchestrator
from app.services.storage import StorageService

router = APIRouter()


@router.get("", response_model=list[BidTaskResponse])
def list_tasks(
    limit: int = 50,
    status: str | None = None,
    q: str | None = None,
    db: Session = Depends(get_db),
):
    orchestrator = BidOrchestrator(db)
    return orchestrator.list_tasks(limit=limit, status=status, q=q)


@router.post("/upload", response_model=BidTaskResponse)
async def upload_tender(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    if not file.filename or not file.filename.lower().endswith((".docx", ".doc", ".pdf")):
        raise HTTPException(400, "仅支持 Word / PDF 招标文件")

    storage = StorageService()
    object_key = await storage.upload(file)
    orchestrator = BidOrchestrator(db)
    return orchestrator.create_task(filename=file.filename, object_key=object_key)


@router.get("/{task_id}", response_model=BidTaskResponse)
def get_task(task_id: str, db: Session = Depends(get_db)):
    orchestrator = BidOrchestrator(db)
    task = orchestrator.get_task(task_id)
    if not task:
        raise HTTPException(404, "任务不存在")
    return task


@router.get("/{task_id}/parse", response_model=TenderParseResult)
def get_parse_result(task_id: str, db: Session = Depends(get_db)):
    orchestrator = BidOrchestrator(db)
    try:
        return orchestrator.get_parse_result(task_id)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/{task_id}/parse", response_model=TenderParseResult)
def parse_tender(task_id: str, db: Session = Depends(get_db)):
    orchestrator = BidOrchestrator(db)
    try:
        result = orchestrator.parse_tender(task_id)
        return TenderParseResult(**result)
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(400, str(e)) from e


@router.post("/{task_id}/score", response_model=ScoringResult)
def score_tender(
    task_id: str,
    body: ScoreRequest,
    db: Session = Depends(get_db),
):
    orchestrator = BidOrchestrator(db)
    try:
        result = orchestrator.score_tender(
            task_id, domain=body.domain, partial_credit=body.partial_credit,
            use_history_match=body.use_history_match,
        )
        return ScoringResult(**result)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/{task_id}/parse-and-score")
def parse_and_score(
    task_id: str,
    body: ParseAndScoreRequest,
    db: Session = Depends(get_db),
):
    orchestrator = BidOrchestrator(db)
    try:
        return orchestrator.parse_and_score(
            task_id,
            domain=body.domain,
            partial_credit=body.partial_credit,
            use_history_match=body.use_history_match,
        )
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(400, str(e)) from e


@router.post("/{task_id}/confirm")
def confirm_score(
    task_id: str,
    body: ConfirmScoreRequest,
    db: Session = Depends(get_db),
):
    orchestrator = BidOrchestrator(db)
    try:
        return orchestrator.confirm_score(
            task_id, approved=body.approved, comment=body.comment
        )
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/{task_id}/summary", response_model=ScoringSummary)
def get_scoring_summary(task_id: str, db: Session = Depends(get_db)):
    from app.services.scoring_service import ScoringService

    service = ScoringService(db)
    try:
        return service.get_summary(task_id)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e


@router.get("/{task_id}/detect-domain", response_model=DomainDetectResult)
def detect_domain(task_id: str, db: Session = Depends(get_db)):
    """P3：从招标文件识别行业领域（能源/金融/制造等）"""
    orchestrator = BidOrchestrator(db)
    try:
        return DomainDetectResult(**orchestrator.detect_domain(task_id))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/{task_id}/outline", response_model=OutlineResponse)
def get_outline(task_id: str, db: Session = Depends(get_db)):
    """对标喜鹊 /outline2：读标后生成投标大纲"""
    orchestrator = BidOrchestrator(db)
    try:
        return OutlineResponse(**orchestrator.generate_outline(task_id))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/{task_id}/risk-review", response_model=RiskReviewResponse)
def risk_review(task_id: str, db: Session = Depends(get_db)):
    """对标喜鹊 /riskReview：废标项、缺项、低置信度风险审查"""
    orchestrator = BidOrchestrator(db)
    try:
        return RiskReviewResponse(**orchestrator.risk_review(task_id))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/{task_id}/business-checklist", response_model=BusinessChecklistResponse)
def business_checklist(task_id: str, db: Session = Depends(get_db)):
    """对标喜鹊商务资料清单：资质/财务/人员/案例准备项"""
    orchestrator = BidOrchestrator(db)
    try:
        return BusinessChecklistResponse(**orchestrator.business_checklist(task_id))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/{task_id}/historical-packages")
def list_historical_packages(task_id: str, db: Session = Depends(get_db)):
    """以标写标：列出可参考的历史中标标书包"""
    orchestrator = BidOrchestrator(db)
    try:
        return orchestrator.list_historical_packages(task_id)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/{task_id}/evaluation", response_model=BidEvaluationResponse)
def bid_evaluation(task_id: str, db: Session = Depends(get_db)):
    """投标评估：投/慎投/不投建议与缺口清单"""
    orchestrator = BidOrchestrator(db)
    try:
        return BidEvaluationResponse(**orchestrator.bid_evaluation(task_id))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/{task_id}/duplicate-check", response_model=DuplicateCheckResponse)
def duplicate_check(task_id: str, db: Session = Depends(get_db)):
    """标书查重：与历史中标标书比对相似度"""
    orchestrator = BidOrchestrator(db)
    try:
        return DuplicateCheckResponse(**orchestrator.duplicate_check(task_id))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/{task_id}/evidence-chains", response_model=EvidenceChainListResponse)
def evidence_chains(
    task_id: str, mode: str = "reference", db: Session = Depends(get_db)
):
    """证据链：案例类评分项闭环证明材料检查"""
    orchestrator = BidOrchestrator(db)
    try:
        return EvidenceChainListResponse(**orchestrator.evidence_chains(task_id, mode))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/{task_id}/tender-diff", response_model=TenderDiffResponse)
def tender_diff(task_id: str, db: Session = Depends(get_db)):
    """招标演变：与历史招标文件要求对比"""
    orchestrator = BidOrchestrator(db)
    try:
        return TenderDiffResponse(**orchestrator.tender_diff(task_id))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/{task_id}/comprehensive-review", response_model=ComprehensiveReviewResponse)
def comprehensive_review(task_id: str, db: Session = Depends(get_db)):
    """标书审查：风险 + 清单 + 模板覆盖综合审查"""
    orchestrator = BidOrchestrator(db)
    try:
        data = orchestrator.comprehensive_review(task_id)
        return ComprehensiveReviewResponse(**data)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/{task_id}/chapter", response_model=ChapterGenerateResponse)
def generate_chapter(
    task_id: str,
    body: ChapterGenerateRequest,
    db: Session = Depends(get_db),
):
    """对标喜鹊 /chapter：单章节定点补写"""
    orchestrator = BidOrchestrator(db)
    try:
        return ChapterGenerateResponse(**orchestrator.generate_chapter(
            task_id,
            body.requirement_id,
            output_mode=body.output_mode,
            custom_instruction=body.custom_instruction,
        ))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/{task_id}/generate", response_model=BidOutputResponse)
def generate_bid(
    task_id: str,
    body: GenerateBidRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """P2/P3：分模块生成 Word。后台异步执行，立即返回 generating 状态；
    前端轮询任务状态，draft_ready 后调用 /output 获取结果。"""
    orchestrator = BidOrchestrator(db)
    try:
        result = orchestrator.start_generation(
            task_id,
            modules=body.modules,
            options={
                "output_mode": body.output_mode,
                "evidence_mode": body.evidence_mode,
                "include_images": body.include_images,
                "use_tender_template": body.use_tender_template,
                "use_standard_template": body.use_standard_template,
            },
            scheduler=background_tasks.add_task,
            domain=body.domain,
        )
        return _to_output_response(task_id, result)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/{task_id}/output", response_model=BidOutputResponse)
def get_bid_output(task_id: str, db: Session = Depends(get_db)):
    orchestrator = BidOrchestrator(db)
    try:
        info = orchestrator.get_output(task_id)
        return _to_output_response(task_id, info)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e


@router.get("/{task_id}/download")
def download_bid_file(
    task_id: str,
    file: str = "merged",
    db: Session = Depends(get_db),
):
    """
    下载生成的 Word 文件
    file=merged | business | technical
    """
    orchestrator = BidOrchestrator(db)
    try:
        path = orchestrator.resolve_download_path(task_id, file)
        if not path.exists():
            raise HTTPException(404, "文件不存在")
        return FileResponse(
            path=str(path),
            filename=path.name,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(404, str(e)) from e


def _to_output_response(task_id: str, data: dict) -> BidOutputResponse:
    modules = [
        ModuleOutputInfo(
            module=m.get("module", ""),
            path=m.get("path", ""),
            item_count=m.get("item_count", 0),
            gap_count=m.get("gap_count", 0),
        )
        for m in data.get("modules", [])
    ]
    return BidOutputResponse(
        task_id=task_id,
        status=data.get("status", "draft_ready"),
        output_mode=data.get("output_mode", "hybrid"),
        evidence_mode=data.get("evidence_mode", "reference"),
        domain=data.get("domain"),
        project_name=data.get("project_name"),
        output_dir=data.get("output_dir"),
        merged=data.get("merged"),
        modules=modules,
        total_gaps=data.get("total_gaps", 0),
        evidence_chains=data.get("evidence_chains", []),
    )
