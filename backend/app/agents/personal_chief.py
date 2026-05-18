from __future__ import annotations

import json
import os
from typing import AsyncGenerator, Iterable

from app.common.config import config

try:
    from langchain.agents import create_agent
    from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
    from langchain_core.tools import tool
    from langchain_openai import ChatOpenAI
    from langchain_google_genai import ChatGoogleGenerativeAI

    try:
        from langchain_tavily import TavilySearch
    except ImportError:
        TavilySearch = None

    LANGCHAIN_AVAILABLE = True
except ImportError:
    LANGCHAIN_AVAILABLE = False
    AIMessage = BaseMessage = HumanMessage = SystemMessage = None
    ChatOpenAI = None
    ChatGoogleGenerativeAI = None
    TavilySearch = None
    create_agent = None
    tool = None


SYSTEM_PROMPT = """
You are a pragmatic assistant.
Use web search for recent or changing information.
Use get_user_location for location questions.
Keep answers short and direct.
Use Markdown for structured answers.
Use fenced code blocks for code.
When the user uploads images, analyze visible content carefully and mention uncertainty when details are unclear.
When a chart would make the answer clearer, include a fenced chart block with JSON:
```chart
{"type":"bar","title":"Example","labels":["A","B"],"values":[10,20]}
```
""".strip()


class PersonalChief:
    def __init__(self):
        self.responses = [
            "I received your question, but the LLM configuration is unavailable.",
            "Local fallback mode is active, so I cannot search the web or read location data.",
            "Please configure LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, and TAVILY_API_KEY.",
        ]
        self.llm = None
        if config.LLM_API_KEY and LANGCHAIN_AVAILABLE:
            self._init_llm()

    def _init_llm(self):
        try:
            self.llm = ChatGoogleGenerativeAI(
                api_key=config.LLM_API_KEY,
                base_url=config.llm_base_url,
                model=config.LLM_MODEL,
                streaming=config.LLM_STREAM,
                temperature=config.LLM_TEMPERATURE,
            )
        except Exception as e:
            print(f"[WARNING] Failed to initialize LLM: {e}")
            self.llm = None

    @staticmethod
    def _extract_text(value) -> str:
        content = getattr(value, "content", value)
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = []
            for part in content:
                if isinstance(part, str):
                    parts.append(part)
                elif isinstance(part, dict):
                    parts.append(str(part.get("text") or part.get("content") or ""))
            return "".join(parts)
        return str(content or "")

    @staticmethod
    def _build_messages(
        history: Iterable[dict] | None,
        prompt: str,
        user_location: dict | None = None,
        images: list[str] | None = None,
    ) -> list[BaseMessage]:
        messages: list[BaseMessage] = []

        if user_location:
            messages.append(
                SystemMessage(
                    content="Location context: " + json.dumps(user_location, ensure_ascii=False)
                )
            )

        for item in history or []:
            role = item.get("role")
            content = str(item.get("content") or "").strip()
            if not content:
                continue

            if role == "assistant":
                messages.append(AIMessage(content=content))
            elif role == "user":
                messages.append(HumanMessage(content=content))

        if images:
            content = [{"type": "text", "text": prompt}]
            content.extend(
                {"type": "image_url", "image_url": {"url": image}}
                for image in images
                if image
            )
            messages.append(HumanMessage(content=content))
        else:
            messages.append(HumanMessage(content=prompt))
        return messages

    def _build_tools(self, user_location: dict | None = None):
        tools = []

        if TavilySearch and config.TAVILY_API_KEY:
            os.environ.setdefault("TAVILY_API_KEY", config.TAVILY_API_KEY)
            tools.append(TavilySearch(max_results=5))

        @tool
        def get_user_location() -> str:
            """Return the user's location data from the current request."""
            if user_location:
                return json.dumps(
                    {
                        "source": "browser_geolocation",
                        "status": "available",
                        **user_location,
                    },
                    ensure_ascii=False,
                )
            return json.dumps(
                {
                    "source": "unavailable",
                    "error": "No browser geolocation was authorized.",
                },
                ensure_ascii=False,
            )

        tools.append(get_user_location)
        return tools

    def _create_agent(self, user_location: dict | None = None):
        if not self.llm:
            return None
        return create_agent(
            model=self.llm,
            tools=self._build_tools(user_location),
            system_prompt=SYSTEM_PROMPT,
        )

    async def stream_response(
        self,
        prompt: str,
        history: Iterable[dict] | None = None,
        user_location: dict | None = None,
        images: list[str] | None = None,
    ) -> AsyncGenerator[str, None]:
        agent = self._create_agent(user_location)
        if agent and config.LLM_STREAM:
            try:
                messages = self._build_messages(history, prompt, user_location, images)
                async for token, _ in agent.astream(
                    {"messages": messages},
                    stream_mode="messages",
                ):
                    text = self._extract_text(token)
                    if text:
                        yield text
                return
            except Exception as e:
                print(f"[ERROR] LangChain agent stream request failed: {e}")

        fallback = self.responses[hash(prompt) % len(self.responses)]
        for char in fallback:
            yield char

    async def stream_events(
        self,
        prompt: str,
        history: Iterable[dict] | None = None,
        user_location: dict | None = None,
        images: list[str] | None = None,
    ) -> AsyncGenerator[dict, None]:
        yield {"type": "status", "content": "正在准备上下文"}

        agent = self._create_agent(user_location)
        if not agent or not config.LLM_STREAM:
            yield {"type": "status", "content": "本地兜底回复"}
            async for chunk in self.stream_response(prompt, history, user_location, images):
                yield {"type": "text", "content": chunk}
            yield {"type": "done", "content": "完成"}
            return

        try:
            messages = self._build_messages(history, prompt, user_location, images)
            yield {"type": "status", "content": "正在调用模型"}

            async for event in agent.astream_events(
                {"messages": messages},
                version="v2",
            ):
                event_name = event.get("event")
                event_data = event.get("data") or {}
                run_name = event.get("name") or "tool"

                if event_name == "on_chat_model_stream":
                    chunk = event_data.get("chunk")
                    text = self._extract_text(chunk)
                    if text:
                        yield {"type": "text", "content": text}
                elif event_name == "on_tool_start":
                    yield {
                        "type": "tool_start",
                        "name": run_name,
                        "content": "开始调用工具",
                    }
                elif event_name == "on_tool_end":
                    output = event_data.get("output")
                    yield {
                        "type": "tool_end",
                        "name": run_name,
                        "content": self._extract_text(output)[:800],
                    }
                elif event_name == "on_chain_start":
                    yield {"type": "status", "content": "任务开始"}
                elif event_name == "on_chain_end":
                    yield {"type": "status", "content": "任务完成"}

            yield {"type": "done", "content": "完成"}
        except Exception as e:
            print(f"[ERROR] LangChain event stream failed: {e}")
            yield {"type": "error", "content": "模型调用失败，已切换到兜底回复。"}
            async for chunk in self.stream_response(prompt, history, user_location, images):
                yield {"type": "text", "content": chunk}
            yield {"type": "done", "content": "完成"}


personal_chief = PersonalChief()
