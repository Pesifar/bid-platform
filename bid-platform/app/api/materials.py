"""素材管理 API"""

from typing import Optional

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.material import MaterialResponse
from app.services.material_service import MaterialService

router = APIRouter()


@router.post("/upload", response_model=MaterialResponse)
async def upload_material(
    category: str,
    domain: str = "general",
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """
    上传公司素材（资质、财务、方案等）
    category: material | solution
    domain: general | energy | finance | manufacturing
    """
    service = MaterialService(db)
    return await service.upload(category=category, domain=domain, file=file)


@router.get("/", response_model=list[MaterialResponse])
def list_materials(
    category: Optional[str] = None,
    domain: Optional[str] = None,
    db: Session = Depends(get_db),
):
    service = MaterialService(db)
    return service.list_materials(category=category, domain=domain)
