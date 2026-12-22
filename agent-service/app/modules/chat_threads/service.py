from uuid import UUID

from langchain_core.messages import HumanMessage, AIMessage
from langgraph.graph.state import CompiledStateGraph
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.chat_threads.exceptions import ChatThreadNotFoundError
from app.modules.chat_threads.models import ChatThread
from app.modules.chat_threads.repository import ChatThreadRepository
from app.modules.chat_threads.schemas import ChatMessageResponse, ChatHistoryResponse


class ChatThreadService:
    def __init__(self, session: AsyncSession, agent):
        self.session = session
        self.repository = ChatThreadRepository(session)
        ##删除对话和查询对话（不需要repository里对数据库的操作，langchain自带，所以整个大类需要注入agent类）
        self.agent: CompiledStateGraph = agent
    #创建添加对话
    async def add(self, user_id: int, title: str) -> ChatThread:
        #`async with self.session.begin():` 就是：**开启一个事务，代码块结束时自动提交；如果里面抛异常，自动回滚**
        # ```
        # 写 begin 的版本
        #async with self.session.begin():
        #    ...

        # 手动版本
        #tx = await self.session.begin()
        #try:
        #    ...
        #    await tx.commit()
        #except Exception:
        #    await tx.rollback()
        #    raise
        #```

        #`begin` 代表：创建一个新的事务（transaction）。数据库里多条增、改操作放在同一个事务里，满足「要么全部成功，要么全部失败」。
        async with self.session.begin():
            chat_thread = ChatThread(user_id=user_id, title=title)
            await self.repository.add(chat_thread)
            # flush 拿到数据库生成的 created_at / updated_at 和主键，
            # 否则在事务里直接 return，响应模型会因为时间字段为 None 而校验失败。
            await self.session.flush()
        return chat_thread
    
    #查询当前用户的所有会话列表，按更新时间倒序排列
    # （优先显示在左边，如果修改对话名，先查再改）
    async def query_by_user_id(self, user_id: int) -> list[ChatThread]:
        return await self.repository.query_by_user_id(user_id)
    
    #更新会话名称
    #先查再修改
    #****注意！！先查询校验再修改 这个saql里只要查询到以后保存到一个变量里，
    # 直接修改变量就可以修改数据库里的值，但是这样时间不会更新，这里实际是一个查询，
    # 在service里再修改flush()，才会更新数据库里的时间
    async def rename(
            self,
            user_id: int,
            thread_id: UUID,
            title: str,
    ) -> ChatThread:
        async with self.session.begin():
            #先查询
            chat_thread = await self.repository.required_owner(user_id, thread_id)
            #如果没有查到，说明这个会话不存在或者不属于这个用户，抛异常，写入exceptions.py异常文件里
            if not chat_thread:
                raise ChatThreadNotFoundError()
            #sqlaxxx特殊性可以查询完以后赋予变量，直接对变量修改，commit或begin完成后在数据库里会自动更新
            chat_thread.title = title
            #这里改完变量数据库里不会自动更新更新时间，需要flush()，然后refresh()，
            # 才能更新数据库里的时间
            #flush()：把当前事务里所有的变更发给数据库执行，但不提交事务，
            #    数据库里的数据还没真正改变。
            await self.session.flush()
            #refresh()：从数据库里重新加载这个对象的最新状态，更新到内存对象里。
            #    因为 flush 之后数据库里已经有了新的值，所以 refresh 会把最新
            await self.session.refresh(chat_thread)
        return chat_thread
    
    #删除对话（不需要repository里对数据库的操作，langchain自带，所以整个大类需要注入agent类）
    async def delete(
            self,
            thread_id: UUID,
            user_id: int,
    ) -> None:
        async with self.session.begin():
            #检验当前对话是否属于当前用户
            chat_thread = await self.repository.required_owner(user_id, thread_id)
            if not chat_thread:
                raise ChatThreadNotFoundError()
            #删除数据库checkpoint表里的对话记录，使用langchain里的adelete_thread直接删除
            await self.agent.checkpointer.adelete_thread(thread_id)
            #删除数据库对话表里的对话
            await self.repository.delete(chat_thread)

    #查询指定对话的历史（不需要repository里对数据库的操作，langchain自带，所以整个大类需要注入agent类）
    #前端点击会话按钮就触发get调用获取当前用户及其会话id
    async def get_chat_history(
            self,
            user_id: int,
            thread_id: UUID
    ):
        #需要先检验当前会话是否属于当前用户
        chat_thread = await self.repository.required_owner(user_id, thread_id)

        if not chat_thread:
            raise ChatThreadNotFoundError()

        config = {
            "configurable": {
                "thread_id": thread_id
            }
        }
        #langchain自带的agent.aget_state自动获取最后一张快照（即最新的指定的历史对话）
        state_snapshot = await self.agent.aget_state(config)
        #整个对话内容获取直接取到message里面的values
        values = state_snapshot.values
        messages = []
         #封装历史信息为json格式给前端展示，下面再转成schemas返回给前端
         #用字典get('messages', [])若无对话则直接返回无对话（健壮性）
        for message in state_snapshot.values.get('messages', []):
            if isinstance(message, HumanMessage):
                role = "user"
            elif isinstance(message, AIMessage):
                role = "assistant"
            else:
                #空则跳过
                continue
            #messages里的content有时是列表
            #StateSnapshot(values={'messages: [HumanMessage(content='hi', additional_kwargs={},
                #response_metadata={}, id='9fad887d-1dce-4fae-9536-a893f5597009'), AIMessage
                #(content=[{'type’:‘text’，‘text’:‘你好!我是安心保智能保险顾问，很高兴为你服务!....]})
            # 有时是字符串，但是content要求一定是字符串，所以用langchain里的的text方法保证取出字符串
            content = message.text

            if content:
                #组成schemas里封装好的的ChatMessageResponse类
                messages.append(ChatMessageResponse(role=role, content=content))

        return ChatHistoryResponse(thread_id=thread_id, messages=messages)