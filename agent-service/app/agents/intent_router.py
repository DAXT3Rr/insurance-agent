from typing import Literal
import re
from langchain.chat_models import init_chat_model
from langchain_core.messages import SystemMessage, HumanMessage
from app.core.logging import get_logger
from app.agents.schemas import RouteResult
from app.core.config import settings

logger = get_logger(__name__)

SYSTEM_PROMPT = """
你是保险商城智能客服的意图识别节点，请判断用户消息应该交给哪个工作流。

intent只能从以下选项中选择：
- recommendation_plan: 保险产品咨询、条款定义、保障责任与免责、产品推荐、方案管理和投保咨询
- claim：办理或咨询实际理赔的报案、申请流程、材料和进度
- human_handoff：投诉、高风险问题或用户明确要求人工服务
- chitchat：与保险业务无关的普通聊天
- fallback：无法判断用户意图

优先判断本轮用户明确提出的请求，历史上下文用于补充指代以及延续省略的业务信息。
询问合同中的术语、定义或适用条件，属于 recommendation_plan。例如“保险人是指谁？谁有资格作为保险金申请人？”或“还没买，这款滑雪摔伤赔不赔？”。
询问怎么报案、怎么提交本人案件的材料或个人赔款进度，属于 claim。例如“我已经提交理赔申请，帮我查进度”或“我刚发生了事故，怎么申请理赔？”。
出现“赔款”或“申请人”时，按用户是在了解条款定义还是办理理赔来判断。
"""


class IntentRouter:
    def __init__(self):
        #初始化模型
        model = init_chat_model(
            settings.llm.chat_model,
            base_url=settings.llm.base_url,
            api_key=settings.llm.api_key,
            extra_body =  {
                "thinking": {
                    "type": "disabled",
                }
            }
        )
        #绑定langchain里的结构化输出，输入一个类（schemas里的意图识别结果类）指定其路由结果
        self.model_with_structured_output = model.with_structured_output(RouteResult)

    #意图识别
    def route(
            self,
            query: str,#用户本来提问
            context: str#历史对话上下文（上一轮工作流名字、上一轮agent回复的信息）
    ) -> RouteResult | str:
        try:
            # 寒暄识别
            intent = match_social_intent(query)
            #是寒暄时：
            if intent:
                #直接调用代码的寒暄回复（回复的是str，在orchestrator里判断后返回）
                return response_by_social_intent(intent)
            # 基于模型识别意图
            result:RouteResult = self.model_with_structured_output.invoke(
                [
                    #系统提示词
                    SystemMessage(content=SYSTEM_PROMPT),
                    HumanMessage(content=f"用户问题{query}\n历史上下文{context}\n"),
                ]
            )

        except Exception:
            #兜底方案：需要更多信息
            return RouteResult(intent="fallback", reason="")

        logger.info(f"意图识别完成，intent: {result.intent}，reason：{result.reason}")
        return result
# 基于规则的识别是否为寒暄

# 寒暄类型枚举
SocialIntent = Literal["greeting", "thanks", "goodbye"]
# 寒暄的匹配规则
SOCIAL_PATTERNS = {
    "greeting": (
        r"(你|您)?好(呀|啊|哦)?",
        r"嗨",
        r"哈喽",
        r"hello",
        r"hi",
        r"在吗",
    ),
    "thanks": (
        r"谢谢(你|您)?",
        r"多谢(你|您)?",
        r"感谢(你|您)?",
        r"辛苦了",
    ),
    "goodbye": (
        r"再见",
        r"拜拜",
        r"先这样",
        r"没事了",
    ),
}
# 寒暄的固定回复
SOCIAL_RESPONSES = {
    "greeting": "您好，我是您的保险顾问，可以帮您咨询产品、推荐方案或办理理赔。",
    "thanks": "不客气，后续有保险问题可以随时问我。",
    "goodbye": "好的，后续需要帮助时随时联系我。",
}

def normalize_message(message: str) -> str:
    """格式化消息，去掉无效字符"""
    return re.sub(r"[\s，。！？、,.!?~～]", "", message).lower()


def match_social_intent(message: str) -> SocialIntent | None:
    """基于规则匹配的路由"""

    normalized = normalize_message(message)
    for intent, patterns in SOCIAL_PATTERNS.items():
        if any(re.fullmatch(pattern, normalized) for pattern in patterns):
            return intent
    return None

def response_by_social_intent(intent: SocialIntent):
    """根据规则识别出的意图返回固定回复"""

    return SOCIAL_RESPONSES.get(intent)


#导入就会自动创建
router = IntentRouter()