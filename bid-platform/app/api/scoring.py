"""评分 API"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.bid import ScoringResult, ScoringSummary
from app.services.scoring_service import ScoringService

router = APIRouter()


@router.get("/{task_id}", response_model=ScoringResult)
def get_scoring_detail(task_id: str, db: Session = Depends(get_db)):
    """评分明细：每项需求、分值、匹配素材、缺口原因"""
    service = ScoringService(db)
    try:
        return service.get_result(task_id)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e


@router.get("/{task_id}/summary", response_model=ScoringSummary)
def get_scoring_summary(task_id: str, db: Session = Depends(get_db)):
    service = ScoringService(db)
    try:
        return service.get_summary(task_id)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
