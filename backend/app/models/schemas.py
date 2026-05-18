from pydantic import BaseModel, Field
from typing import Optional


class LoginRequest(BaseModel):
    username: str
    password: str


class RegisterRequest(BaseModel):
    username: str
    password: str
    email: Optional[str] = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str


class UserLocation(BaseModel):
    latitude: float
    longitude: float
    accuracy: Optional[float] = None
    address: Optional[str] = None


class ChatRequest(BaseModel):
    prompt: str
    session_id: Optional[int] = None
    location: Optional[UserLocation] = None
    images: list[str] = Field(default_factory=list)


class ImageAgentRequest(BaseModel):
    prompt: str
    size: str = "1024x1024"
    quality: str = "high"
    max_iterations: int = Field(default=2, ge=1, le=3)


class ImageAgentEvaluation(BaseModel):
    passed: bool
    score: int
    reason: str
    missing_terms: list[str] = Field(default_factory=list)


class ImageAgentResponse(BaseModel):
    prompt: str
    enhanced_prompt: str
    final_prompt: str
    image: str
    model: str
    iterations: int
    evaluation: ImageAgentEvaluation
    steps: list[str]


class MessageItem(BaseModel):
    id: int
    role: str
    content: str
    created_at: str


class MessageListResponse(BaseModel):
    messages: list[MessageItem]


class ChatSessionItem(BaseModel):
    id: int
    title: str
    created_at: str
    updated_at: str


class ChatSessionResponse(BaseModel):
    session: ChatSessionItem


class ChatSessionListResponse(BaseModel):
    sessions: list[ChatSessionItem]


class OssSignRequest(BaseModel):
    filename: str
    content_type: Optional[str] = None


class OssSignResponse(BaseModel):
    upload_url: str
    file_url: str
