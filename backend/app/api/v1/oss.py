from fastapi import APIRouter, Depends
from app.models.schemas import OssSignRequest, OssSignResponse
from app.common.auth import get_current_user

router = APIRouter(prefix="/oss", tags=["oss"])


@router.post("/sign", response_model=OssSignResponse)
async def get_upload_sign(request: OssSignRequest, username: str = Depends(get_current_user)):
    upload_url = f"https://your-oss-bucket.oss-cn-hangzhou.aliyuncs.com/{request.filename}"
    file_url = f"https://your-oss-bucket.oss-cn-hangzhou.aliyuncs.com/{request.filename}"

    return OssSignResponse(
        upload_url=upload_url,
        file_url=file_url
    )