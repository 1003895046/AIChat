from __future__ import annotations

import json
import os
import re
from typing import Any, AsyncGenerator, Iterable, Literal, TypedDict

from app.common.config import config

try:
    from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
    from langchain_openai import ChatOpenAI

    try:
        from langchain_tavily import TavilySearch
    except ImportError:
        TavilySearch = None

    try:
        from langgraph.graph import END, StateGraph
        from langgraph.checkpoint.memory import MemorySaver
    except ImportError:
        END = None
        StateGraph = None
        MemorySaver = None

    LANGCHAIN_AVAILABLE = True
except ImportError:
    LANGCHAIN_AVAILABLE = False
    AIMessage = BaseMessage = HumanMessage = SystemMessage = None
    ChatOpenAI = None
    TavilySearch = None
    END = None
    StateGraph = None
    MemorySaver = None


Intent = Literal["drug", "symptom", "emergency", "image", "general"]
PipelineStatus = Literal["running", "need_more_info", "emergency", "completed", "failed"]


EMERGENCY_PATTERNS = [
    r"胸痛|胸闷.*(严重|持续|出汗|放射)",
    r"呼吸困难|喘不上气|窒息",
    r"昏迷|失去意识|意识不清",
    r"中风|口角歪斜|说话不清|一侧无力",
    r"大出血|止不住血",
    r"严重过敏|喉头水肿|全身风团",
    r"自杀|轻生|想死",
    r"抽搐|癫痫发作",
    r"休克|血压很低",
    r"剧烈头痛.*(突然|爆炸)",
]

DRUG_PATTERNS = [
    r"药|用药|服药|服用|口服|外用|吃.*片|胶囊|颗粒|滴剂|喷雾|剂量|用量|副作用|不良反应|禁忌|相互作用|说明书|抗生素|止痛药|降压药|胰岛素",
    r"能不能.*(一起吃|同服|联用)|可以.*(一起吃|同服|联用)|饭前|饭后|空腹|睡前|漏服|补服|停药|换药|过量|中毒",
    r"布洛芬|对乙酰氨基酚|阿司匹林|华法林|二甲双胍|头孢|阿莫西林|奥美拉唑|蒙脱石散|氯雷他定|西替利嗪|左氧氟沙星|硝苯地平|氨氯地平|美托洛尔|缬沙坦|阿托伐他汀|瑞舒伐他汀",
    r"[\u4e00-\u9fa5]{1,8}(片|胶囊|颗粒|口服液|注射液|滴眼液|软膏|乳膏|喷雾剂)",
]

SYMPTOM_PATTERNS = [
    r"疼|痛|发烧|发热|咳嗽|头晕|恶心|呕吐|腹泻|皮疹|乏力|症状|不舒服|难受|肿|出血",
]

REQUIRED_SYMPTOM_FIELDS = {
    "duration": ["多久", "几天", "小时", "持续", "开始", "昨", "今天", "周"],
    "severity": ["严重", "轻微", "剧烈", "评分", "几分", "加重", "缓解"],
    "age_or_group": ["岁", "年龄", "儿童", "老人", "孕", "男", "女"],
}


class MedicalState(TypedDict, total=False):
    session_id: str
    prompt: str
    history_summary: str
    user_location: dict | None
    images: list[str]
    intent: Intent
    symptoms: dict[str, Any]
    knowledge: str
    risk: dict[str, Any]
    image_analysis: dict[str, Any]
    response: str
    follow_up_question: str
    status: PipelineStatus
    errors: list[dict[str, str]]
    steps: list[dict[str, Any]]


class MedicalMultiAgent:
    def __init__(self):
        self.llm = None
        self.checkpointer = MemorySaver() if MemorySaver else None
        self.pending_states: dict[str, MedicalState] = {}
        self.graph = None

        if config.LLM_API_KEY and LANGCHAIN_AVAILABLE:
            self._init_llm()
        if StateGraph and END:
            self.graph = self._build_graph()

    def _init_llm(self):
        try:
            self.llm = ChatOpenAI(
                api_key=config.LLM_API_KEY,
                base_url=config.llm_base_url,
                model=config.LLM_MODEL,
                streaming=False,
                temperature=min(config.LLM_TEMPERATURE, 0.4),
            )
        except Exception as e:
            print(f"[WARNING] Failed to initialize medical LLM: {e}")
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
    def _history_summary(history: Iterable[dict] | None) -> str:
        rows = []
        for item in history or []:
            role = item.get("role", "unknown")
            content = str(item.get("content") or "").strip()
            if content:
                rows.append(f"{role}: {content[:500]}")
        return "\n".join(rows[-8:])

    @staticmethod
    def _match_any(patterns: list[str], text: str) -> bool:
        return any(re.search(pattern, text, flags=re.IGNORECASE) for pattern in patterns)

    def _detect_emergency(self, prompt: str) -> bool:
        return self._match_any(EMERGENCY_PATTERNS, prompt)

    def _heuristic_intent(self, prompt: str) -> Intent:
        if self._detect_emergency(prompt):
            return "emergency"
        if self._match_any(DRUG_PATTERNS, prompt):
            return "drug"
        if self._match_any(SYMPTOM_PATTERNS, prompt):
            return "symptom"
        return "general"

    async def _llm_text(self, system_prompt: str, user_prompt: str) -> str:
        if not self.llm:
            return ""
        try:
            message = await self.llm.ainvoke(
                [
                    SystemMessage(content=system_prompt),
                    HumanMessage(content=user_prompt),
                ]
            )
            return self._extract_text(message).strip()
        except Exception as e:
            print(f"[ERROR] medical LLM call failed: {e}")
            return ""

    async def _llm_vision_text(
        self,
        system_prompt: str,
        user_prompt: str,
        images: list[str],
    ) -> str:
        if not self.llm or not images:
            return ""
        try:
            content: list[dict[str, Any]] = [{"type": "text", "text": user_prompt}]
            content.extend(
                {"type": "image_url", "image_url": {"url": image}}
                for image in images[:4]
                if image
            )
            message = await self.llm.ainvoke(
                [
                    SystemMessage(content=system_prompt),
                    HumanMessage(content=content),
                ]
            )
            return self._extract_text(message).strip()
        except Exception as e:
            print(f"[ERROR] medical vision LLM call failed: {e}")
            return ""

    @staticmethod
    def _classify_image_topic(prompt: str) -> str:
        if re.search(r"药|用药|药盒|药瓶|处方|说明书|药片|片剂|胶囊|剂量|副作用|禁忌", prompt):
            return "drug"
        if re.search(r"病原|细菌|病毒|真菌|寄生虫|培养|涂片|镜检|检验|报告|化验|阳性|阴性", prompt):
            return "pathogen"
        if re.search(r"皮疹|伤口|红肿|脓|感染|疼|痛|发烧|咳嗽|症状|不舒服", prompt):
            return "symptom"
        return "unknown"

    async def _image_drug_pathogen_agent(self, state: MedicalState) -> MedicalState:
        prompt = state["prompt"]
        images = state.get("images", [])
        topic = self._classify_image_topic(prompt)
        fallback_by_topic = {
            "drug": (
                "我已收到药物相关图片。请尽量补充或确认图片中的药品通用名、规格、生产厂家、"
                "有效期、当前剂量、用药目的、年龄/孕哺情况、基础疾病和正在同服的药物。"
                "如果图片是处方或药盒，不建议仅凭图片自行调整剂量。"
            ),
            "pathogen": (
                "我已收到病原/检验相关图片。请补充报告项目、标本来源、采样时间、阳性/阴性结果、"
                "参考范围、当前症状、体温和是否已用抗生素。单张图片不能替代检验科和医生解读。"
            ),
            "symptom": (
                "我已收到症状相关图片。请补充症状开始时间、疼痛或瘙痒程度、是否发热、是否扩散、"
                "既往病史、过敏史和近期用药。若出现呼吸困难、意识异常、快速加重或大面积感染，请及时急诊。"
            ),
            "unknown": (
                "我已收到图片。请说明图片希望我重点分析的是药品、检验/病原结果，还是身体症状。"
                "医疗图片只能作为初步参考，不能替代线下检查和诊断。"
            ),
        }
        vision_text = await self._llm_vision_text(
            (
                "你是图片分析药物病原 Agent。只做医疗图片初筛，不能确诊。"
                "先判断图片类型：drug、pathogen、symptom、report 或 unknown。"
                "如果是药物图片，关注药名/规格/剂型/有效期/警示语/用药风险。"
                "如果是病原或检验图片，关注标本、项目、结果、参考范围和需就医信号。"
                "如果图像不清晰，要明确说明不确定，并要求用户补充文字信息。"
                "输出中文，结构为：图片类型、可见信息、风险提示、下一步需要补充。"
            ),
            f"用户问题：{prompt}",
            images,
        )
        state["image_analysis"] = {
            "topic": topic,
            "image_count": len(images),
            "analysis": vision_text or fallback_by_topic[topic],
        }
        state["status"] = "completed"
        state["response"] = state["image_analysis"]["analysis"]
        return self._record_step(state, "ImageDrugPathogenAgent", state["image_analysis"])

    @staticmethod
    def _drug_fallback_response(prompt: str, state: MedicalState) -> str:
        image_analysis = state.get("image_analysis", {}).get("analysis", "")
        sections = []
        if image_analysis:
            sections.append(f"**图片初步分析**\n{image_analysis}")

        if re.search(r"布洛芬|ibuprofen", prompt, flags=re.IGNORECASE):
            sections.append(
                "**布洛芬用药要点**\n"
                "- 布洛芬属于非甾体抗炎药，常用于发热、头痛、牙痛、肌肉痛、痛经等短期缓解。\n"
                "- 通常建议随餐或餐后服用，减少胃部不适；不要和其他同类止痛药随意叠加。\n"
                "- 常见副作用包括胃痛、反酸、恶心、头晕、皮疹，少数人可能出现胃出血、肾功能受影响或过敏。\n"
                "- 有胃溃疡/消化道出血史、严重肝肾病、阿司匹林或 NSAIDs 过敏、正在用华法林等抗凝药、孕晚期人群，应先问医生或药师。\n"
                "- 若高热持续、疼痛加重、黑便/呕血、呼吸困难、面唇肿胀或皮疹快速扩散，请及时就医。"
            )
        else:
            sections.append(
                "**药物咨询要点**\n"
                "- 我可以帮你核对药品用途、规格剂量、服用时间、常见副作用、禁忌和相互作用。\n"
                "- 为了更准确，请补充药品通用名、规格/剂量、年龄、孕哺情况、基础疾病、过敏史和正在同服的药物。\n"
                "- 不建议仅凭线上建议自行加量、减量、停药或替换处方药。"
            )

        return "\n\n".join(sections)

    async def _router(self, state: MedicalState) -> MedicalState:
        prompt = state["prompt"]
        intent = self._heuristic_intent(prompt)
        if self.llm and intent == "general":
            raw = await self._llm_text(
                "你是医疗问诊意图路由器。只输出 drug、symptom、emergency 或 general。",
                f"用户输入：{prompt}",
            )
            normalized = raw.lower()
            if "emergency" in normalized:
                intent = "emergency"
            elif "drug" in normalized:
                intent = "drug"
            elif "symptom" in normalized:
                intent = "symptom"

        state["intent"] = intent
        return self._record_step(state, "Router", {"intent": intent})

    async def _drug_agent(self, state: MedicalState) -> MedicalState:
        prompt = state["prompt"]
        history = state.get("history_summary", "")
        fallback = self._drug_fallback_response(prompt, state)
        text = await self._llm_text(
            (
                "你是药物咨询 Agent。回答必须谨慎，不能替代医生处方。"
                "重点说明：适应症核对、剂量核对、禁忌/相互作用、何时就医。"
                "如果信息不足，先列出需要补充的信息。"
            ),
            f"历史：\n{history}\n\n用户问题：{prompt}",
        )
        state["response"] = text or fallback
        state["status"] = "completed"
        return self._record_step(state, "DrugAgent", {"response": state["response"][:500]})

    async def _general_agent(self, state: MedicalState) -> MedicalState:
        state["response"] = (
            "我更适合处理药物咨询、症状问诊和紧急风险识别。"
            "如果你有不适症状，请告诉我症状、持续时间、严重程度、年龄/性别、基础病和正在用药。"
        )
        state["status"] = "completed"
        return self._record_step(state, "GeneralAgent", {"response": state["response"]})

    async def _emergency_agent(self, state: MedicalState) -> MedicalState:
        state["intent"] = "emergency"
        state["status"] = "emergency"
        state["response"] = (
            "这可能属于紧急情况。请立即拨打当地急救电话，或尽快前往最近急诊。\n\n"
            "在等待救援时：\n"
            "1. 不要自行驾车前往医院。\n"
            "2. 保持呼吸道通畅，避免进食饮水。\n"
            "3. 若出现意识不清、胸痛、呼吸困难、大出血、抽搐或疑似中风，请优先急救处理。\n"
            "4. 准备好既往病史、过敏史、正在服用的药物和发病时间。"
        )
        return self._record_step(state, "EmergencyAgent", {"response": state["response"]})

    async def _symptom_collector(self, state: MedicalState) -> MedicalState:
        prompt = state["prompt"]
        combined = f"{state.get('history_summary', '')}\n{prompt}"
        missing = [
            name
            for name, keywords in REQUIRED_SYMPTOM_FIELDS.items()
            if not any(keyword in combined for keyword in keywords)
        ]

        symptoms = {
            "raw_input": prompt,
            "missing_fields": missing,
            "has_images": bool(state.get("images")),
        }
        if missing:
            question_map = {
                "duration": "症状从什么时候开始，已经持续多久？",
                "severity": "严重程度如何，例如 0-10 分大概几分，是否正在加重？",
                "age_or_group": "患者年龄、性别，以及是否孕期/哺乳期或儿童/老人？",
            }
            questions = [question_map[field] for field in missing]
            state["symptoms"] = symptoms
            state["follow_up_question"] = "为了继续判断，请补充：\n" + "\n".join(f"- {q}" for q in questions)
            state["status"] = "need_more_info"
            return self._record_step(state, "Agent1SymptomCollector", symptoms)

        extracted = await self._llm_text(
            (
                "你是症状收集 Agent。将用户描述结构化为 JSON，字段包括 chief_complaint、duration、"
                "severity、associated_symptoms、medical_history、medications、red_flags。只输出 JSON。"
            ),
            combined,
        )
        symptoms["structured"] = extracted or prompt
        state["symptoms"] = symptoms
        state["status"] = "running"
        return self._record_step(state, "Agent1SymptomCollector", symptoms)

    async def _knowledge_retriever(self, state: MedicalState) -> MedicalState:
        query = state["prompt"]
        knowledge = ""
        if TavilySearch and config.TAVILY_API_KEY:
            try:
                os.environ.setdefault("TAVILY_API_KEY", config.TAVILY_API_KEY)
                search = TavilySearch(max_results=4)
                result = await search.ainvoke({"query": f"医学指南 症状 风险 {query}"})
                knowledge = self._extract_text(result)[:2500]
            except Exception as e:
                self._append_error(state, "Agent2KnowledgeRetriever", str(e))

        if not knowledge:
            knowledge = (
                "内置医学常识：优先识别红旗症状；症状评估需结合持续时间、严重程度、伴随症状、年龄、"
                "基础疾病、孕哺状态和用药史；不能仅凭在线问诊给出确诊。"
            )
        state["knowledge"] = knowledge
        return self._record_step(state, "Agent2KnowledgeRetriever", {"knowledge": knowledge[:700]})

    async def _risk_assessor(self, state: MedicalState) -> MedicalState:
        if self._detect_emergency(state["prompt"]):
            state["risk"] = {"level": "emergency", "reason": "命中紧急症状规则"}
            state["status"] = "emergency"
            return self._record_step(state, "Agent3RiskAssessor", state["risk"])

        raw = await self._llm_text(
            (
                "你是医疗风险评估 Agent。基于症状和知识，输出 JSON："
                "{\"level\":\"low|medium|high|emergency\",\"reason\":\"...\",\"red_flags\":[...]}"
                "。不能输出确诊。"
            ),
            json.dumps(
                {
                    "symptoms": state.get("symptoms"),
                    "knowledge": state.get("knowledge"),
                    "prompt": state.get("prompt"),
                },
                ensure_ascii=False,
            ),
        )
        level = "medium"
        if re.search(r"emergency|急诊|立即就医", raw, flags=re.IGNORECASE):
            level = "emergency"
        elif re.search(r"high|高", raw, flags=re.IGNORECASE):
            level = "high"
        elif re.search(r"low|低", raw, flags=re.IGNORECASE):
            level = "low"
        state["risk"] = {"level": level, "raw": raw or "规则评估：中等风险，需结合更多信息。"}
        state["status"] = "emergency" if level == "emergency" else "running"
        return self._record_step(state, "Agent3RiskAssessor", state["risk"])

    async def _advice_generator(self, state: MedicalState) -> MedicalState:
        if state.get("status") == "emergency":
            return await self._emergency_agent(state)

        text = await self._llm_text(
            (
                "你是医疗建议生成 Agent。用中文输出，结构包括：可能方向、居家观察/处理、"
                "需要尽快就医的信号、建议补充的信息。避免确诊和处方化用药。"
            ),
            json.dumps(
                {
                    "user_input": state.get("prompt"),
                    "symptoms": state.get("symptoms"),
                    "knowledge": state.get("knowledge"),
                    "risk": state.get("risk"),
                    "location": state.get("user_location"),
                },
                ensure_ascii=False,
            ),
        )
        state["response"] = text or (
            "根据目前信息，建议先观察症状变化并补充持续时间、严重程度、年龄/基础病和用药史。"
            "如症状快速加重、出现胸痛/呼吸困难/意识异常/持续高热等，请立即就医。"
        )
        state["status"] = "completed"
        return self._record_step(state, "Agent4AdviceGenerator", {"response": state["response"][:700]})

    def _record_step(self, state: MedicalState, name: str, output: Any) -> MedicalState:
        state.setdefault("steps", []).append({"agent": name, "output": output})
        return state

    def _append_error(self, state: MedicalState, agent: str, error: str) -> None:
        state.setdefault("errors", []).append({"agent": agent, "error": error[:500]})

    async def _safe_call(self, state: MedicalState, agent_name: str, func) -> MedicalState:
        try:
            return await func(state)
        except Exception as e:
            self._append_error(state, agent_name, str(e))
            state["status"] = "failed"
            return self._record_step(state, agent_name, {"error": str(e)})

    def _build_graph(self):
        graph = StateGraph(MedicalState)

        async def collect(state: MedicalState):
            return await self._safe_call(state, "Agent1SymptomCollector", self._symptom_collector)

        async def retrieve(state: MedicalState):
            return await self._safe_call(state, "Agent2KnowledgeRetriever", self._knowledge_retriever)

        async def assess(state: MedicalState):
            return await self._safe_call(state, "Agent3RiskAssessor", self._risk_assessor)

        async def advise(state: MedicalState):
            return await self._safe_call(state, "Agent4AdviceGenerator", self._advice_generator)

        graph.add_node("collect_symptoms", collect)
        graph.add_node("retrieve_knowledge", retrieve)
        graph.add_node("assess_risk", assess)
        graph.add_node("generate_advice", advise)
        graph.set_entry_point("collect_symptoms")
        graph.add_conditional_edges(
            "collect_symptoms",
            lambda state: "exit" if state.get("status") in {"need_more_info", "emergency", "failed"} else "next",
            {"exit": END, "next": "retrieve_knowledge"},
        )
        graph.add_edge("retrieve_knowledge", "assess_risk")
        graph.add_conditional_edges(
            "assess_risk",
            lambda state: "emergency" if state.get("status") == "emergency" else "next",
            {"emergency": "generate_advice", "next": "generate_advice"},
        )
        graph.add_edge("generate_advice", END)
        return graph.compile(checkpointer=self.checkpointer) if self.checkpointer else graph.compile()

    def _initial_state(
        self,
        prompt: str,
        history: Iterable[dict] | None,
        user_location: dict | None,
        images: list[str] | None,
        session_id: int | str | None,
    ) -> MedicalState:
        key = str(session_id or "default")
        prior = self.pending_states.pop(key, None)
        merged_prompt = prompt
        history_summary = self._history_summary(history)
        if prior and prior.get("status") == "need_more_info":
            merged_prompt = (
                f"上一轮问诊信息：{prior.get('prompt')}\n"
                f"上一轮追问：{prior.get('follow_up_question')}\n"
                f"用户补充：{prompt}"
            )
        return {
            "session_id": key,
            "prompt": merged_prompt,
            "history_summary": history_summary,
            "user_location": user_location,
            "images": images or [],
            "status": "running",
            "steps": prior.get("steps", []) if prior else [],
            "errors": [],
        }

    async def _run_pipeline(self, state: MedicalState) -> MedicalState:
        if self.graph:
            config_payload = {"configurable": {"thread_id": state["session_id"]}}
            return await self.graph.ainvoke(state, config=config_payload)

        state = await self._safe_call(state, "Agent1SymptomCollector", self._symptom_collector)
        if state.get("status") in {"need_more_info", "emergency", "failed"}:
            return state
        state = await self._safe_call(state, "Agent2KnowledgeRetriever", self._knowledge_retriever)
        state = await self._safe_call(state, "Agent3RiskAssessor", self._risk_assessor)
        state = await self._safe_call(state, "Agent4AdviceGenerator", self._advice_generator)
        return state

    async def stream_events(
        self,
        prompt: str,
        history: Iterable[dict] | None = None,
        user_location: dict | None = None,
        images: list[str] | None = None,
        session_id: int | str | None = None,
    ) -> AsyncGenerator[dict, None]:
        state = self._initial_state(prompt, history, user_location, images, session_id)
        session_key = state["session_id"]

        if self._detect_emergency(prompt):
            yield {"type": "status", "content": "检测到紧急风险，已跳过路由并进入急救处理"}
            state = await self._emergency_agent(state)
            yield {"type": "text", "content": state["response"]}
            yield {"type": "done", "content": "完成"}
            return

        if state.get("images"):
            yield {"type": "status", "content": "图片分析药物病原 Agent 正在识别图片"}
            state = await self._safe_call(state, "ImageDrugPathogenAgent", self._image_drug_pathogen_agent)
            image_topic = state.get("image_analysis", {}).get("topic", "unknown")
            yield {"type": "tool_end", "name": "ImageDrugPathogenAgent", "content": f"图片类型：{image_topic}"}

            if image_topic == "drug":
                yield {"type": "status", "content": "图片疑似药物信息，转交药物 Agent"}
                state = await self._safe_call(state, "DrugAgent", self._drug_agent)
            elif image_topic in {"pathogen", "symptom"}:
                yield {"type": "status", "content": "图片疑似病原/症状信息，进入 LangGraph 问诊 Pipeline"}
                state["intent"] = "symptom"
                state = await self._run_pipeline(state)
            else:
                yield {"type": "text", "content": state.get("response", "已完成图片分析。")}
                yield {"type": "done", "content": "完成"}
                return

            for step in state.get("steps", [])[-6:]:
                yield {
                    "type": "tool_end",
                    "name": step.get("agent", "agent"),
                    "content": json.dumps(step.get("output"), ensure_ascii=False)[:900],
                }

            if state.get("status") == "need_more_info":
                self.pending_states[session_key] = state
                yield {"type": "status", "content": "信息不足，已保存当前图片问诊状态，等待用户补充后继续"}
                yield {"type": "text", "content": state.get("follow_up_question", "请补充更多图片或症状信息。")}
            elif state.get("status") == "failed":
                yield {"type": "error", "content": "图片分析或后续 Agent 执行失败，已隔离错误"}
                yield {"type": "text", "content": state.get("response", "图片分析暂时失败，请补充图片中的文字信息或重新上传更清晰图片。")}
            else:
                yield {"type": "text", "content": state.get("response", "已完成图片分析。")}
            yield {"type": "done", "content": "完成"}
            return

        yield {"type": "status", "content": "Router 正在判断问诊意图"}
        state = await self._safe_call(state, "Router", self._router)
        intent = state.get("intent", "general")
        yield {"type": "tool_end", "name": "Router", "content": f"意图：{intent}"}

        if intent == "drug":
            yield {"type": "status", "content": "药物 Agent 正在处理"}
            state = await self._safe_call(state, "DrugAgent", self._drug_agent)
        elif intent == "symptom":
            yield {"type": "status", "content": "LangGraph Pipeline 已启动：症状收集 -> 知识检索 -> 风险评估 -> 建议生成"}
            state = await self._run_pipeline(state)
        elif intent == "emergency":
            yield {"type": "status", "content": "进入紧急处理"}
            state = await self._emergency_agent(state)
        else:
            state = await self._safe_call(state, "GeneralAgent", self._general_agent)

        for step in state.get("steps", [])[-6:]:
            yield {
                "type": "tool_end",
                "name": step.get("agent", "agent"),
                "content": json.dumps(step.get("output"), ensure_ascii=False)[:900],
            }

        if state.get("status") == "need_more_info":
            self.pending_states[session_key] = state
            yield {"type": "status", "content": "信息不足，已保存当前问诊状态，等待用户补充后继续"}
            yield {"type": "text", "content": state.get("follow_up_question", "请补充更多症状信息。")}
        elif state.get("status") == "failed":
            yield {"type": "error", "content": "某个 Agent 执行失败，已隔离错误并给出兜底建议"}
            yield {
                "type": "text",
                "content": (
                    "抱歉，问诊流水线部分失败。请补充症状、持续时间、严重程度、年龄/基础病和用药史；"
                    "如出现胸痛、呼吸困难、意识异常、大出血等，请立即急诊。"
                ),
            }
        else:
            yield {"type": "text", "content": state.get("response", "已完成处理。")}

        yield {"type": "done", "content": "完成"}


medical_multi_agent = MedicalMultiAgent()
