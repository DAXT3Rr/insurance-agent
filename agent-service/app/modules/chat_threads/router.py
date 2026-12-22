from fastapi import APIRouter, Depends, Response, status, Request
from sqlalchemy.ext.asyncio import AsyncSession

from uuid import UUID

from app.infra.database import get_session
from app.modules.chat_threads.models import ChatThread
from app.modules.chat_threads.schemas import ChatThreadResponse, ChatThreadCreate, ChatHistoryResponse
from app.modules.chat_threads.service import ChatThreadService
from app.middleware.auth import CurrentUser
router = APIRouter(prefix="/api/v1/chat-threads", tags=["会话管理的接口"])
#
# （1）进入agent页面：
#      触发get，查询当前用户所有对话显示在左边
#     
# （2）点击创建对话的时候：
#     触发post，利用uuid创建了对话id以及session.add
#     （`session.add(xxx)` 只是**把对象加到会话的待变更追踪列表**，是内存操作，不是立刻发 SQL 到数据库。，service里用了begin会完成自动提交）

# （3）用户与agent对话[chat文件夹内操作]：
#     langchain中自动执行checkpoint的保存到数据库表（checkpoint在main中实例化了）

# （4）切换对话列表：
#     发出get直接查询当前用户的指定会话历史

def get_service(
        #这里的Request是fastapi里的，main中将agent挂载到app的公共变量satate中，
        # 而创建fastapi实例会自动生成一个request实例，
        # 这个request就可以从公共变量state中取得挂载的agent
        request: Request,
        session: AsyncSession = Depends(get_session),
):
    agent = request.app.state.agent
    return ChatThreadService(session, agent)

#创建会话，在创建会话的时候，会用uuid生成会话，且id自动往数据库表中对应的用户填（id标识用于做会话记录）
#返回校验：response_model=ChatThreadResponse返回到前端的必须是ChatThreadResponse类型，fsatapi会进行校验
@router.post("", response_model=ChatThreadResponse)
async def create_chat_thread(
        #入参校验为ChatThreadCreate
        request: ChatThreadCreate,
        #视频里用户信息通过请求头获取（感觉太简单了，我记得是在token加密获取），fastapi里有对应函数(header())提取请求头
        #user_id: int = header("X-User-ID"),
        #这里`user: CurrentUser` 在middleware的auth中定义，
        # 它内部完成：读取 `Authorization` 请求头 → 解析 JWT → 校验 token → 取出用户信息，
        # 最后封装成 `CurrentUser` 对象给你直接用。
        #前端：请求头带上 Authorization: Bearer eyJxxxx.xxx.xxx
        #        ↓
        #FastAPI 自动解析参数 user: CurrentUser
        #        ↓
        #CurrentUser 是一个自定义依赖（一般用 Depends 封装）
        #        ↓
        #取出 token、校验签名、过期时间、解析 payload，拿到 user_id
        #        ↓
        #返回一个 CurrentUser 实例，里面有 id 等字段
        #        ↓
        #路由里直接 `user.id` 拿用户编号传给 service
                #JWT 全称 **JSON Web Token**，是目前后端 API 最主流的**身份认证令牌**。
                #简单理解：用户登录成功后，服务器生成一串带签名的字符串，前端每次请求都带上它，服务器通过校验签名就能确认「你是谁、有没有权限」，不用每次都查数据库、不用存 session。
                #JWT 保证的是**内容不能被改**，不保证内容看不见。所以**绝对不能在 payload 里放密码、密钥这类敏感信息**，只放用户 ID、角色、过期时间这类非敏感身份信息。
                #三、用户密码：绝对不能明文存数据库：
                        # ### 标准方案：单向哈希（bcrypt、argon2） + 随机盐（每个密码在哈希前，都会拼接一段随机生成的字符串（盐），再做哈希。）
                        #核心思路：**密码只能从明文算成哈希值，不能从哈希值反推回明文**。
                        #完整流程举例：
                        #（1）用户注册时：
                                # 用户输入的明文密码
                                #raw_password = "123456"
                                # 生成随机盐，并用盐+密码计算哈希值
                                #salt = bcrypt.gensalt()
                                #password_hash = bcrypt.hashpw(raw_password.encode("utf-8"), salt)
                        #（2）用户登录时：
                        # 用户输入的密码
                                #input_password = "123456"
                                # 从数据库取出该用户的哈希值
                                #stored_hash = user.password_hash
                                # 用同样的算法计算，对比是否一致
                                #if bcrypt.checkpw(input_password.encode("utf-8"), stored_hash.encode("utf-8")):
                                    # 密码正确，登录成功
                                #    pass
                                #else:
                                    # 密码错误
                                #    pass
        user: CurrentUser,
        #这里因为是fastapi所以不需要用model_validator验证，直接用pydantic的BaseModel就行了
        #depend实现依赖注入（为了注入agent和session）
        service: ChatThreadService = Depends(get_service),
):
    return await service.add(user.id, request.title)

 
#查询当前用户的所有会话列表，按更新时间倒序排列
# 因为“”所以一打开页面会自动根据用户先在左边列出所有会话框
# 点进去再调用绘画历史
# （如果要修改对话名，先查再改）
@router.get("", response_model=list[ChatThreadResponse])
async def query_by_user_id(
        user: CurrentUser,
        service: ChatThreadService = Depends(get_service)
)->list[ChatThread]:
    return await service.query_by_user_id(user.id)


#大部分用put这里规范用patch，put是整体替换，patch是局部更新
#- **PUT**：整体替换，用你传的完整对象，**覆盖替换**数据库里的整条记录
#- **PATCH**：局部更新，只修改你指定的字段，其他字段保持不变

#"/{thread_id}"：路径参数，表示这个接口的 URL 里必须带上会话 ID，比如 `/api/v1/chat-threads/123e4567-e89b-12d3-a456-426614174000`，FastAPI 会自动把这个 UUID 解析出来，传给 `thread_id` 参数。

#如会话里的schemas校验：
#1. **前端传给后端（请求 / 入参校验）**
#     async def rename_chat_thread(
#        thread_id: UUID,
#        request: ChatThreadCreate,
#        user: CurrentUser,
#        service: ChatThreadService = Depends(get_service),
#       ):
#     里的函数参数定义（request: ChatThreadCreate）进行校验
#   - 如果是 `request: ChatThreadCreate` 这种：`ChatThreadCreate` 是 `BaseModel`，Pydantic 完整校验（必填、类型、自定义验证器），失败返回 422。
#   - 如果是零散 `Query`、`Path` 参数（`category: str | None`）：底层也是 Pydantic，但属于简单参数校验，不是完整的 BaseModel 对象。
#2. **后端发给前端（响应 / 出参校验）**
#     @router.patch("/{thread_id}", response_model=ChatThreadResponse)里
#   - 依靠 `response_model=XXXResponse`，`XXXResponse` 也是 `BaseModel` 子类。
#   - 可以你自己提前 `model_validate` 转好；也可以直接返回 ORM，fastapi框架内部帮你校验、过滤字段、序列化。
#   - 校验失败一般是服务端问题，不是 422。
#更改会话标题
@router.patch("/{thread_id}", response_model=ChatThreadResponse)
async def rename_chat_thread(
        thread_id: UUID,
        #这里的ChatThreadCreate是前端传来的，会用pydantic做校验
            #FastAPI 会扫描这个函数的参数列表：
                #1. `thread_id: UUID` → 路径参数，用 `UUID` 规则解析校验；
                #2. `request: ChatThreadCreate`：
                #   - 它不是 `Path` / `Query` / `Depends`；
                #   - FastAPI 约定：这种没有标记、是 Pydantic `BaseModel` 类型的参数，默认就代表**从请求体 body 拿 JSON**；
                #   - 它看到类型是 `ChatThreadCreate`，就拿这个类去解析、校验，而不是别的 Schema。
                #不是靠名字 `request`，是靠**类型注解**。
        #1. 前端发过来的是 `application/json`，FastAPI 先把它解析成 Python 字典（`dict`）。
        #2. FastAPI 扫描路由函数参数：
        #   - 如果某个参数的**类型注解是 `BaseModel` 的子类**，并且没有被 `Path / Query / Depends` 标记，FastAPI 就认定：这个参数从请求体拿数据，交给这个 Pydantic 模型。
        #   - 一个接口默认只能有一个这样的 body 模型。
        #不是 “前端返回了一个类”，前端只有字典；Pydantic 拿这个字典去实例化模型、做校验。
        
        #fastapi内部校验示例近似为：
        # 1. 把网络上的 json 字符串转成 python 字典
                #raw_data = {"title": "新标题"}
        #2. 用你标注的那个 BaseModel 子类校验 + 构造实例
        #req = ChatThreadCreate.model_validate(raw_data)
        #`model_validate` 做这些校验：
                #- 检查字典里有没有必填字段；
                #- 检查每个字段的类型是否匹配（要求 `str`，传数字就报错）；
                #- 执行你写的 `@field_validator` 自定义校验；
                #- 校验全部通过，返回这个模型实例（即ChatThreadCreate的实例），给你的函数使用；
                #- 校验失败，直接返回 422，你的 `rename` 函数不会跑。
        ##！！！前端给 JSON → FastAPI 转成字典 → 按你写的 `BaseModel` 子类规则校验字典 → 生成模型实例给函数。！！！！
        request: ChatThreadCreate,
        user: CurrentUser,
        service: ChatThreadService = Depends(get_service),
):
    return await service.rename(user.id, thread_id, request.title)

#删除当前用户指定对话
@router.delete("/{thread_id}")
async def delete(
        thread_id: UUID,
        user: CurrentUser,
        service: ChatThreadService = Depends(get_service),
)->Response:
    await service.delete(thread_id, user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

#获取当前用户指定对话的历史（刷新仍然保留当前对话）
@router.get("/{thread_id}/messages", response_model=ChatHistoryResponse)
async def get_messages(
        thread_id: UUID,
        user: CurrentUser,
        service: ChatThreadService = Depends(get_service)
):
    return await service.get_chat_history(user.id, thread_id)
