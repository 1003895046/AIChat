from fastapi import APIRouter
from app.api.v1 import chat, oss, auth, image_agent

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(chat.router)
api_router.include_router(oss.router)
api_router.include_router(image_agent.router)
