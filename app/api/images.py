"""图片库 API"""

from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.bid import ImageUploadResponse
from app.services.image_library import ImageLibrary

router = APIRouter()


@router.post("/upload", response_model=ImageUploadResponse)
async def upload_image(
    file: UploadFile = File(...),
    image_type: Optional[str] = Form(None),
    domain: str = Form("general"),
    requires_fresh: bool = Form(False),
    db: Session = Depends(get_db),
):
    """上传图片素材（社保截图、场地照片、合同关键页等）"""
    lib = ImageLibrary(db)
    try:
        asset = await lib.upload(
            file, image_type=image_type, domain=domain, requires_fresh=requires_fresh
        )
        meta = asset.metadata_json or {}
        return ImageUploadResponse(
            id=asset.id,
            title=asset.title,
            image_type=meta.get("image_type", "general"),
            file_path=asset.file_path,
            domain=asset.domain,
            requires_fresh=meta.get("requires_fresh", False),
        )
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/", response_model=List[ImageUploadResponse])
def list_images(
    image_type: Optional[str] = None,
    domain: Optional[str] = None,
    db: Session = Depends(get_db),
):
    lib = ImageLibrary(db)
    rows = lib.list_images(image_type=image_type, domain=domain)
    return [
        ImageUploadResponse(
            id=r.id,
            title=r.title,
            image_type=(r.metadata_json or {}).get("image_type", "general"),
            file_path=r.file_path,
            domain=r.domain,
            requires_fresh=(r.metadata_json or {}).get("requires_fresh", False),
        )
        for r in rows
    ]


@router.get("/{image_id}/file")
def get_image_file(image_id: str, db: Session = Depends(get_db)):
    """返回图片文件，供前端预览"""
    from pathlib import Path

    from fastapi.responses import FileResponse

    from app.models.entities import MaterialAsset

    asset = (
        db.query(MaterialAsset)
        .filter(MaterialAsset.id == image_id, MaterialAsset.category == "image")
        .first()
    )
    if not asset:
        raise HTTPException(404, "图片不存在")
    path = Path(asset.file_path)
    if not path.is_file():
        raise HTTPException(404, "图片文件不存在")
    media = "image/jpeg"
    suffix = path.suffix.lower()
    if suffix == ".png":
        media = "image/png"
    elif suffix == ".gif":
        media = "image/gif"
    elif suffix == ".webp":
        media = "image/webp"
    return FileResponse(path=str(path), media_type=media, filename=path.name)
