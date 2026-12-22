from fastapi.sse import ServerSentEvent
from langchain_core.messages import HumanMessage, AIMessage
from langgraph.graph.state import CompiledStateGraph
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.modules.chat.schema import ChatRequest
from app.modules.chat_threads.exceptions import ChatThreadNotFoundError
from app.modules.chat_threads.repository import ChatThreadRepository

#- `ChatService.chat()`：**是接口业务方法，接收前端发过来的请求体对象 `ChatRequest`（Pydantic 入参），内部跑 agent 流式对话**
#- `ProductService.list_candidates()和list_products`：**只是内部查询逻辑，只管返回数据库 ORM 实体 `Product`，不负责构造返回给前端的响应对象**；`ProductResponse` 的转换放在路由那一层。
#区别在于：
#1. 产品和会话接口：入参简单，就是一组筛选条件，适合直接散开传；你们项目选择把 DTO 转换放在路由；
#2. 聊天接口：入参是一组强关联的对话信息（thread_id + message），适合封装成 `ChatRequest` 一次性传进来，路由校验完直接交给 service。

class ChatService:
    def __init__(
            self,
            #CompiledStateGraph为langchain定义的类型
            #传入agent的类型是CompiledStateGraph，表示一个编译后的状态图，用于管理对话状态和逻辑
            agent: CompiledStateGraph,
            session: AsyncSession
    ):
        self.agent = agent
        #为了做对话与用户的id校验
        self.repository = ChatThreadRepository(session)
   #聊天功能
    async def chat(
            self,
            request: ChatRequest,
            user_id: int
    ):
        #判断当前thread_id是否属于当前用户，在chat_thread文件夹的repository里
        #java中可以在第一次请求过来的时候缓存在redis中
        chat_threads = await self.repository.required_owner(user_id, request.thread_id)

        if not chat_threads:
            raise ChatThreadNotFoundError

        _input = {
            "messages": [
                HumanMessage(request.message)
            ]
        }
        #加入会话id对话可以带对应的记忆
        _config = {
            "configurable": {
                "thread_id": request.thread_id
            }
        }
        #流式输出
        stream = await self.agent.astream_events(
            _input,
            _config,
            version="v3"
        )
#- `astream_events` 会源源不断抛出很多不同类型事件：节点开始、节点结束、工具调用、消息输出等，不只有文字；
#- 用 `method == "messages"` 过滤，只拿消息相关事件；
#- 还要区分两种情况：
#  - `AIMessage`：完整消息对象；
#  - `delta`：增量片段（流式增量）；
#- 优点：**在 LangGraph 多节点、工具调用、Agent 流程里能用**，可以捕获工具调用、中间步骤，不只拿文字；
#- 缺点：你要自己判断事件类型，代码稍微繁琐。

#这里用astream_events不行，应为父图可以用，而子图不能用，所以这里选择自己处理stream的消息
        async for event in stream:
            method = event['method']
            if method == 'messages':
                data = event['params']['data'][0]
                if isinstance(data, AIMessage):
                    yield ServerSentEvent(data=data.text, event="message")
                elif data.get('delta') and data['delta'].get('text'):
                    yield ServerSentEvent(data=data['delta'].get('text'), event="message")
        #sse里done表示输出结束
        yield ServerSentEvent(data="END", event="done")