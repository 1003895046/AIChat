from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
import json
from app.models.schemas import (
    ChatRequest,
    ChatSessionItem,
    ChatSessionListResponse,
    ChatSessionResponse,
    MessageListResponse,
    MessageItem,
)
from app.agents.medical_multi_agent import medical_multi_agent
from app.common.auth import get_current_user
from app.common.config import config
from app.common.database import (
    clear_messages,
    count_messages,
    create_chat_session,
    delete_chat_session,
    get_chat_session,
    get_chat_sessions,
    get_or_create_chat_session,
    get_messages,
    get_user_id,
    save_message,
    update_chat_session_title,
)

router = APIRouter(prefix="/chat", tags=["chat"])


def _session_item(session) -> ChatSessionItem:
    return ChatSessionItem(
        id=session["id"],
        title=session["title"],
        created_at=str(session["created_at"]),
        updated_at=str(session["updated_at"]),
    )


@router.get("/sessions", response_model=ChatSessionListResponse)
async def list_chat_sessions(username: str = Depends(get_current_user)):
    user_id = get_user_id(username)
    sessions = get_chat_sessions(user_id)
    if not sessions:
        sessions = [create_chat_session(user_id)]

    return ChatSessionListResponse(sessions=[_session_item(session) for session in sessions])


@router.post("/sessions", response_model=ChatSessionResponse)
async def new_chat_session(username: str = Depends(get_current_user)):
    user_id = get_user_id(username)
    session = create_chat_session(user_id)
    return ChatSessionResponse(session=_session_item(session))


@router.delete("/sessions/{session_id}")
async def remove_chat_session(session_id: int, username: str = Depends(get_current_user)):
    user_id = get_user_id(username)
    if not get_chat_session(user_id, session_id):
        raise HTTPException(status_code=404, detail="Session not found")
    delete_chat_session(user_id, session_id)
    return {"message": "Session deleted"}


@router.post("/stream")
async def chat_stream(request: ChatRequest, username: str = Depends(get_current_user)):
    if not request.prompt.strip() and not request.images:
        raise HTTPException(status_code=400, detail="Please provide a prompt")

    prompt = request.prompt.strip() or "请分析这张图片。"
    images = [image for image in request.images if image][:4]
    user_id = get_user_id(username)
    session = get_or_create_chat_session(user_id, request.session_id)
    session_id = session["id"]
    is_first_user_message = count_messages(user_id, session_id) == 0

    saved_prompt = prompt
    if images:
        saved_prompt = f"[已上传 {len(images)} 张图片]\n{prompt}"
    save_message(user_id, "user", saved_prompt, session_id)
    history_limit = min(config.CHAT_HISTORY_LIMIT, 20)
    history = list(reversed(get_messages(user_id, history_limit, session_id)))

    if is_first_user_message:
        update_chat_session_title(user_id, session_id, prompt[:40])

    async def generate():
        full_response = ""
        try:
            user_location = request.location.model_dump() if request.location else None
            async for event in medical_multi_agent.stream_events(
                prompt,
                history,
                user_location,
                images,
                session_id,
            ):
                if event.get("type") == "text":
                    full_response += event.get("content", "")
                yield json.dumps(event, ensure_ascii=False) + "\n"
        finally:
            if full_response:
                save_message(user_id, "assistant", full_response, session_id)

    return StreamingResponse(generate(), media_type="application/x-ndjson; charset=utf-8")


@router.get("/messages", response_model=MessageListResponse)
async def get_chat_messages(session_id: int | None = None, username: str = Depends(get_current_user)):
    user_id = get_user_id(username)
    session = get_or_create_chat_session(user_id, session_id)
    messages = get_messages(user_id, 200, session["id"])

    return MessageListResponse(
        messages=[
            MessageItem(
                id=msg["id"],
                role=msg["role"],
                content=msg["content"],
                created_at=str(msg["created_at"])
            )
            for msg in reversed(messages)
        ]
    )


@router.delete("/messages")
async def delete_chat_messages(session_id: int | None = None, username: str = Depends(get_current_user)):
    user_id = get_user_id(username)
    clear_messages(user_id, session_id)
    return {"message": "Messages cleared"}
