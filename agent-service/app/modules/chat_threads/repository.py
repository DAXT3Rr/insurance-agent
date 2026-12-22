from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import ChatThread


class ChatThreadRepository:
    def __init__(self, session: AsyncSession):
        self.session = session
    #`session.add(xxx)` 只是**把对象加到会话的待变更追踪列表**，是内存操作，不是立刻发 SQL 到数据库。
    #     它本身是同步方法，没有 `async`，所以不能 `await`。
    #真正去数据库执行插入，是后面统一 flush和commit的时候
    #### 什么是 `commit()`
        #SQLAlchemy 的 `session` 是**事务会话**：
          #- 你 `session.add()` / `session.delete()` 只是在**本地内存里标记要做的变更**，SQL 还没发给数据库。
          #- `await session.commit()` 就是：把这个事务里所有积攒的增、删、改，一次性发给数据库执行，并且**提交事务、持久化到磁盘**。
          #- 如果中途 `rollback()`，这些标记全部作废，数据库不会变。
    #- `self.session.add(obj)`：只是内存里把对象放进追踪列表，纯内存计算，不是 IO，同步方法，不能 await；
    #- `await self.session.scalar(...)`：网络 / 磁盘 IO，要等数据库返回，异步，必须 await；
    #- `await session.commit()`：把变更发给数据库、等待数据库执行，也是 IO，异步，必须 await。
        #- 一条 `select` 执行的时候，SQL 立刻发出去，不需要等 commit；
         #- `commit` 只管写（增删改）的事务提交；
        #- 异步框架里，凡是要等外部服务（数据库、http 请求）的异步函数，都要 `await`。
    async def add(self, chat_thread: ChatThread) -> None:
        self.session.add(chat_thread)


    #查询当前用户的所有会话列表，按更新时间倒序排列（用于修改对话名）
    #SELECT * FROM chat_threads WHERE user_id=1 order by updated_at desc, created_at desc;
    async def query_by_user_id(
            self,
            user_id: int
    )->list[ChatThread]:
        result = await self.session.scalars(
            select(ChatThread)
            .where(ChatThread.user_id == user_id)
            .order_by(
                ChatThread.updated_at.desc(),
                ChatThread.created_at.desc()
            )
        )
        return result.all()
    #验证当前对话是否属于当前用户（修改对话名、查询指定对话的历史都需要验证）
    async def required_owner(
            self,
            user_id: int,
            thread_id: UUID
    ) -> ChatThread | None:
        """校验指定对话是否属于指定用户"""
        #scalar可以返回一个对象或者空
        #select * from chat_threads where user_id=xxx and id=xxx
        chat_thread = await self.session.scalar(
            select(ChatThread)
            .where(ChatThread.user_id == user_id, ChatThread.id == thread_id)
        )
        return chat_thread
    
    #删除对话表里的对话
    async def delete(
            self,
            thread: ChatThread
    ) -> None:
        await self.session.delete(thread)