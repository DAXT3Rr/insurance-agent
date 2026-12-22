import re

from langchain_core.messages import AIMessage, BaseMessage
from langgraph.constants import START, END
from langgraph.graph import StateGraph
from langgraph.types import Command

from .chitchat import init_chitchat_agent
from .insurance_advisor import init_insurance_advisor
from .intent_router import SOCIAL_RESPONSES, normalize_message, router
from .schemas import InsuranceAgentState, Intent, RouteResult

BUSINESS_WORKFLOWS = {"recommendation_plan", "claim"}
FALLBACK_REPLY = "不知道您要干嘛"
CLAIM_STATUS_REPLY = "智能顾问暂不支持查询个人理赔进度。若您已提交理赔申请，请通过承保公司的官方渠道查询进度。"
HUMAN_HANDOFF_REPLY = "智能顾问暂不支持查询人工。"
NON_BUSINESS_REPLIES = {*SOCIAL_RESPONSES.values(), FALLBACK_REPLY, CLAIM_STATUS_REPLY, HUMAN_HANDOFF_REPLY}
NUMBERED_ANSWER_HEADING = re.compile(
    r"^\s*(?:#{1,6}\s*)?(?:\*\*)?(?:问题[一二三四五六七八九十两\d]+|第[一二三四五六七八九十两\d]+个?问题)",
    re.MULTILINE,
)
ORDINAL_QUESTION = re.compile(
    r"(?:请|你)?(?:再|重新)?回答(?:一下|一遍)?"
    r"(?:(?:刚才|之前|上一轮)的?)?第(?:[一二三四五六七八九十两]+|\d+)个?问题"
)

#查找本轮用户消息之前最近一条可展示的ai回复
def find_previous_ai_message(
        messages: list[BaseMessage],
        *,
        skip_replies: set[str] | None = None,
)->str:
    #倒序开始即为最新一条
    for message in reversed(messages[:-1]):
        #排除humanmessages
        if not isinstance(message, AIMessage):
            continue
        #排除tollmessages
        if message.tool_calls:
            continue
        if message.text and (skip_replies is None or message.text not in skip_replies):
            return message.text
    return ""

#意图识别节点（相当于langgraph里的路由节点）
#输入的是基于langgraph的状态
#-> Command[Intent]:里需要与返回一致，路由节点通过这个来指定下一个节点去哪
def route_node(state: InsuranceAgentState) -> Command[Intent]:
    #先获取上一轮的意图
    previous_workflow = state.get("active_workflow", "")
    last_business_workflow = next(
        (
            workflow
            for workflow in (
                previous_workflow,
                state.get("last_business_workflow"),
                state.get("previous_workflow"),
            )
            if workflow in BUSINESS_WORKFLOWS
        ),
        None,
    )
    #从输入的状态中获取聊天信息
    messages = state.get("messages")
    #准备上下文
    #获取用户本轮的提问
    query = messages[-1].content
    references_question = isinstance(query, str) and ORDINAL_QUESTION.fullmatch(normalize_message(query))
    previous_ai_message = find_previous_ai_message(
        messages, skip_replies=NON_BUSINESS_REPLIES if references_question else None
    )
    if references_question and (
        last_business_workflow == "recommendation_plan"
        or (
            len(NUMBERED_ANSWER_HEADING.findall(previous_ai_message)) >= 2
            and re.search(r"保险|保单|保费|保额|投保", previous_ai_message)
        )
    ):
        result = RouteResult(intent="recommendation_plan", reason="按编号追问最近的保险咨询")
    else:
        context = (
            f"上一轮工作流：{previous_workflow}\n"
            f"最近的业务工作流：{last_business_workflow or ''}\n"
            f"上一轮ai_message：{previous_ai_message}"
        )
        result = router.route(query, context)
    #识别出是字符串直接寒暄固定回复（也属于闲聊）
    if isinstance(result, str):
        
        return Command(
            #状态里需要更新的部分
            update={
                #历史消息
                "messages": [AIMessage(content=result)],
                #本轮工作流
                "active_workflow": "chitchat",
                #上一轮工作流
                "previous_workflow": previous_workflow,
                "last_business_workflow": last_business_workflow,
            },
            
            goto=END
        )
    #`state` 是**数据**；
            # `Command` 是**数据 + 控制流指令**。（省去条件边和判断函数）
            # 只返回 state，你只能改状态，不能灵活控制 “下一步往哪走、恢复中断、父子图跳转”。
            #用state还需要设置条件边、判断函数等很麻烦
            #而且command里还有这两个参数可以直接用
            #- `resume`：给 `interrupt` 断点传入回复值，恢复人机暂停；
            #- `graph=Command.PARENT`：在子图里直接跳回父图。
    return Command(
        update={
            "active_workflow": result.intent,
            "previous_workflow": previous_workflow,
            "last_business_workflow": (
                result.intent if result.intent in BUSINESS_WORKFLOWS else last_business_workflow
            ),
        },
        goto=result.intent
    )
#理赔咨询节点
def claim_node(state: InsuranceAgentState):
    return {
        "messages": [
            AIMessage(CLAIM_STATUS_REPLY)
        ]
    }
#人工
def human_handoff_node(state: InsuranceAgentState):
    return {
        "messages": [
            AIMessage(HUMAN_HANDOFF_REPLY)
        ]
    }

#无法识别意图需要更多信息
def fallback_node(state: InsuranceAgentState):
    return {
        "messages": [
            AIMessage(FALLBACK_REPLY)
        ]
    }
#多agent（子图+父图）创建
#这里的checkpoint由main中的生命周期函数创造赋值给下面，不需要再生成
async def init_insurance_agent(check_pointer):
    builder = StateGraph(InsuranceAgentState)
    #意图识别（父）
    builder.add_node("route", route_node)
    #其他都是子agent（图）
    builder.add_node("recommendation_plan", init_insurance_advisor())
    builder.add_node("chitchat", init_chitchat_agent())
    builder.add_node("claim", claim_node)
    builder.add_node("human_handoff", human_handoff_node)
    builder.add_node("fallback", fallback_node)

    builder.add_edge(START, "route")
    #这个图较为简单，正常应该在加一层安全校验节点，这里子图以后直接返回给用户了
    builder.add_edge("recommendation_plan", END)
    builder.add_edge("chitchat", END)
    builder.add_edge("claim", END)
    builder.add_edge("human_handoff", END)
    builder.add_edge("fallback", END)

    return builder.compile(
        checkpointer=check_pointer,
    )






