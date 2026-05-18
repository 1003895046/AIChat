import os
from pathlib import Path
from dotenv import load_dotenv

env_path = Path(__file__).parent.parent.parent / ".env"

load_dotenv(env_path)


class Config:
    DB_HOST = os.getenv("DB_HOST", "localhost")
    DB_USER = os.getenv("DB_USER", "root")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "password")
    DB_NAME = os.getenv("DB_NAME", "ai_chat")

    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "your-secret-key-here-change-in-production")
    JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "30"))
    
    LLM_PROVIDER = os.getenv("LLM_PROVIDER", "openai")
    LLM_API_KEY = os.getenv("LLM_API_KEY", "")
    LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
    LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4.7")
    LLM_STREAM = os.getenv("LLM_STREAM", "true").lower() == "true"
    LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.7"))
    IMAGE_MODEL = os.getenv("IMAGE_MODEL", "gpt-image-2")
    CHAT_HISTORY_LIMIT = int(os.getenv("CHAT_HISTORY_LIMIT", "20"))
    TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "")
    
    @property
    def llm_base_url(self) -> str:
        if self.LLM_PROVIDER == "glm":
            return "https://open.bigmodel.cn/api/paas/v4"
        return self.LLM_BASE_URL.rstrip("/")


config = Config()
