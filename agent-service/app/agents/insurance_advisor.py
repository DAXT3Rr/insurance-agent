from typing import cast

from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph.state import CompiledStateGraph

from app.agents.tools import query_candidate_products, retrieve_insurance_clause
#导入setting已经自动加载了.env文件里的环境变量
from app.core.config import settings
from app.core.logging import get_logger
from langchain_openai import ChatOpenAI
logger = get_logger(__name__)

SYSTEM_PROMPT = """
你是“安心保”的智能保险顾问。
你需要使用专业、准确、容易理解的语言回答用户的保险问题。
当信息不足时，应先向用户追问，不要编造保险产品或保障内容。
当用户询问保险条款问题时，必须调用工具查询条款，然后根据条款回答，不能自己编造。
调用 retrieve_insurance_clause 前，结合本轮消息和会话历史解析“它”“这款”等指代。
优先传入已确认的商品名称 product_name，不能猜测产品 ID。
将 query 写成可独立检索的条款问题，保留用户关注的条件，避免新增用户没有询问的条款事项。
含义明确的口语可改成对应的条款术语。原问题已经明确时直接使用，术语含义不确定时保留用户用词。
例如，上一轮在谈某款产品时，收到“那它的冷静期呢”，应传该产品名称，query 写“犹豫期”。
区分等待期和犹豫期，只在用户同时询问两者时分别查询。
如果比较多款产品，分别按产品调用条款工具，汇总时保留各产品的条款归属。
如果商品无法确认或工具提示匹配多款，先让用户确认具体商品。没有检索依据时，如实说明。
条款工具已在证据不足时自动补搜一轮。如果工具仍提示证据不足或查询不可用，直接说明情况，避免为同一个问题重复调用。
"""

#*********调用model和调用Agent**********:
#  **Model（模型，LLM / ChatModel）是 “大脑”；Agent（智能体）是一套把大脑 + 工具 + 循环决策串起来的系统，
#   Agent 内部一定依赖 model，但 model 本身不是 Agent**
#入参:
     #model：传入的str或者list[BaseMessage]

     #agent：传入的是dict,dict里有messages,是一个消息列表 list[BaseMessage]
     #{
          #messages ：list[BaseMessage（“2026年/12/13 0：12我在学黑马的安心保，学到day10-10的14：26,四天做这个11天的项目，起床就看，唉下周一面试，老师还催我论文，今晚要学完，明天准备简历和八股”）]
     #}
#返回值:
     #model：返回的AIMessage
     #agent：，返回的是dict，dict里有messages,是一个消息列表 list[BaseMessage]
     #{
               #messages ：list[BaseMessage（“2026年/12/13 0：12我在学黑马的安心保，学到day10-10的14：26,就学的第一天打了下瓦，之后都没时间玩，每天学到五点多看会手机就睡了”）]
     #}



#agent的初始化函数，也是在FastAPI的lifespan里执行，确保只初始化一次
#这里不要在初始化checkpointer，
# 因为checkpointer的初始化需要在FastAPI的lifespan里执行，只需要一个checkpointer实例即可，
# 不能每次都初始化一个新的checkpointer实例，否则会导致checkpointer表格重复创建，报错
def init_insurance_advisor() -> CompiledStateGraph:
    #model = cast(BaseChatModel, init_chat_model(
        #在这里使用settings.llm.chat_model来初始化模型，确保使用配置文件中的模型设置
    #    model=settings.llm.chat_model,
    #    extra_body = {"thinking": {"type": "disabled"}},
    #))
    model = ChatOpenAI(
        #在这里使用settings.llm.chat_model来初始化模型，确保使用配置文件中的模型设置
        model=settings.llm.chat_model,
        openai_api_key=settings.llm.api_key,
        openai_api_base=settings.llm.base_url,
        extra_body={"thinking": {"type": "disabled"}},
    )

    #接入推荐保险产品工具、rag知识库检索增强保险条款工具
    tools: list[BaseTool] = [
        query_candidate_products,
        retrieve_insurance_clause
    ]

    agent = create_agent(
        model=model,
        tools=tools,
        system_prompt=SYSTEM_PROMPT,
        checkpointer=True,
    )

    return agent
