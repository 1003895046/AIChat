from fastapi import APIRouter, HTTPException
import hashlib
from app.models.schemas import LoginRequest, RegisterRequest, TokenResponse
from app.common.database import get_user_by_username, create_user
from app.common.auth import create_access_token

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenResponse)
async def register(request: RegisterRequest):
    existing_user = get_user_by_username(request.username)
    if existing_user:
        raise HTTPException(status_code=400, detail="Username already exists")

    try:
        create_user(request.username, request.password, request.email)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    access_token = create_access_token(data={"sub": request.username})
    return {"access_token": access_token, "token_type": "bearer"}


@router.post("/login", response_model=TokenResponse)
async def login(request: LoginRequest):
    user = get_user_by_username(request.username)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid username or password")

    hashed_input = hashlib.sha256(request.password.encode()).hexdigest()
    if hashed_input != user["password"]:
        raise HTTPException(status_code=401, detail="Invalid username or password")

    access_token = create_access_token(data={"sub": user["username"]})
    return {"access_token": access_token, "token_type": "bearer"}