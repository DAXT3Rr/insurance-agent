from fastapi import APIRouter, Depends, Request
from fastapi.sse import EventSourceResponse
from sqlalchemy.ext.asyncio import AsyncSession
from app.middleware.auth import CurrentUser

from app.infra.database import get_session
from app.modules.chat.schema import ChatRequest
from app.modules.chat.service import ChatService

router = APIRouter(prefix="/api/v1/chat", tags=["与AI的会话接口"])

def get_chat_service(
        #这里的Request是fastapi里的
        #`Request` 是 Starlette（FastAPI 底层 Web 框架）提供的类，FastAPI 直接继承复用它。
        #每一次 HTTP 请求进来比如下面的post的时候，FastAPI 都会自动生成一个 **Request 实例**，
        # 代表这一次完整的 HTTP 请求。
        ### 1. `Request` 里面装了什么
        #它封装了本次请求的全部信息：
        #- 请求方法 `GET/POST/PATCH`
        #- url、路径参数、query 参数
        #- 请求头 `headers`、cookie
        #- 原始 body 流
        #- 还有一个 `.app` 属性：指向**整个 Web 应用实例**（就是你 `main.py` 里 `app = FastAPI(...)` 的那个对象）。
        http_request: Request,
        session: AsyncSession = Depends(get_session)
):
    #这里的agent在main里定义，
    # 通过生命函数里的app.state.agent挂载到全局的state上面，
    # 再用fastapi的request（http_request）去取这个挂在全局的state上的agent
    #这里的app不是main里自己定义的app变量名称，是fastapi里request的一个参数，也叫app
    agent = http_request.app.state.agent
    return ChatService(agent, session)

#与大模型交互
#response_class=EventSourceResponse不是返回校验，这里为了sse流式输出所以才用，
# 输出的是一条一条的`ServerSentEvent`，是 SSE 协议事件，
# 不是一次性返回一个 JSON 对象，本身也不适合用 `response_model`。
@router.post("", response_class=EventSourceResponse)
async def chat(
        #这里不需要校验直接由auth里的CurrentUser从请求头提取，不需要符合接口
        user: CurrentUser,
        #入参校验ChatRequest
        # #直接输入包装好的ChatRequest实例
        request: ChatRequest,
        #depend实现依赖注入（为了注入agent和session）
        service: ChatService = Depends(get_chat_service)
):
    #先分两层：`service.chat` 是**异步生成器**，
    # `yield event` 是配合 SSE（EventSourceResponse）流式返回。
#- 前端建立 SSE 长连接
#- 路由开始执行 `async for event in service.chat(...)`
#- 进入 service.chat，开始遍历 agent 的 stream
#- agent 吐出一条事件 → 包装成 `ServerSentEvent` → `yield` 给到路由
#- 路由拿到，`yield` 交给 `EventSourceResponse`(因为设置了response_class=EventSourceResponse)，发给前端
#- 循环，继续要下一条
#- 等 agent 流全部结束，service 执行最后一句 `yield ServerSentEvent(..., done)`
#- 路由拿到这条 done，继续转发，然后 `async for` 循环结束，整个流收尾
    async for event in service.chat(request, user.id):
        yield event
