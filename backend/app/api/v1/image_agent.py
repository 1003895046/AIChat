from fastapi import APIRouter, Depends, HTTPException

from app.agents.image_generation_agent import image_generation_agent
from app.common.auth import get_current_user
from app.models.schemas import ImageAgentRequest, ImageAgentResponse


router = APIRouter(prefix="/image-agent", tags=["image-agent"])


@router.post("/generate", response_model=ImageAgentResponse)
async def generate_image(request: ImageAgentRequest, username: str = Depends(get_current_user)):
    prompt = request.prompt.strip()
    if not prompt:
        raise HTTPException(status_code=400, detail="Please provide an image prompt")

    try:
        return image_generation_agent.run(
            prompt=prompt,
            size=request.size,
            quality=request.quality,
            max_iterations=request.max_iterations,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Image generation failed: {exc}") from exc
