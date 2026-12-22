from sqlalchemy import text

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    create_async_engine,
    async_sessionmaker,
    AsyncSession
)
from typing_extensions import AsyncGenerator

from app.core.config import settings
from app.core.logging import get_logger
#`__name__` 是 Python 内置的**模块名变量**，它的值等于当前文件的「模块导入路径」。
#即：app.infra.database
logger = get_logger(__name__)

if not settings.db or not settings.db.get_url:
    raise RuntimeError("db.url未配置，初始化数据库失败！")

DATABASE_URL = settings.db.get_url
#- `SQLAlchemy（业务 ORM）` → 用 `create_async_engine`，是 SQLAlchemy 封装的连接池，给业务表、ORM 增删改查用；
#- `LangGraph AsyncPostgresSaver` → 用 `psycopg_pool.AsyncConnectionPool`，是 psycopg 官方的连接池，专门给 Agent 记忆、checkpoint 用。

#- engine + 连接池：全局唯一，复用连接，减少创建销毁开销
#- session：每个请求一个，事务隔离，互不干扰
# 创建异步数据库引擎
# `create_async_engine`：创建**异步数据库引擎 + 连接池**，
# 负责底层 TCP 连接管理、SQL 执行、连接复用，相当于数据库的 “总水管”。
#创建 engine 不等于立刻建立数据库 TCP 连接，
# 连接池是「懒加载」的，第一次真正执行 SQL 时才会新建真实连接
engine: AsyncEngine = create_async_engine(
    DATABASE_URL,
    echo = settings.db.echo,# 是否打印SQL语句
    pool_size = settings.db.pool_size,# 连接池中长期保留的连接数
    max_overflow = settings.db.max_overflow,# 连接池满后，允许临时创建的额外连接数
    pool_recycle = settings.db.pool_recycle,# 连接存活超过该时间后，在下次取出时重新创建
    pool_pre_ping = True,# 从连接池取出连接时，先检查连接是否有效
)

# 创建异步 Session 工厂
# `async_sessionmaker`：创建**异步会话工厂**，
# 每次调用生成一个 `AsyncSession`；
# 业务代码通过 session 做 ORM 操作、事务管理，是你写接口时直接用的对象。
AsyncSessionFactory = async_sessionmaker(
    bind=engine,
    autoflush=False,# 执行查询前不自动 flush
    expire_on_commit=False,# commit 后保留 ORM 对象中的属性值
)
#初始化生命周期钩子(在fastapi中)服务启动时执行 `yield` 前的代码，服务停止时执行 `finally` 里的代码
#async def lifespan(app: FastAPI):
#    logger.info("项目启动中，正在初始化...")
#    try:
#        #初次启动时，触发数据库连接池初始化，确保数据库可用
#        await check_database()  # 这里触发第一次真实数据库连接
#        yield
#    finally:
#        #关闭数据库连接池
#        await close_database()
#
#app= FastAPI(
#         title=settings.app.name,
#         debug=settings.app.debug,
#         lifespan=lifespan
#         )
async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """为每个 FastAPI 请求创建独立的 AsyncSession，适用于依赖注入"""
    async with AsyncSessionFactory() as session:
        #`yield`：返回结果后，函数**暂停执行并保留所有运行状态**，下次调用时可以从暂停的位置继续往下执行
        yield session


async def close_database() -> None:
   await engine.dispose()
   logger.info("数据库连接池已关闭")

# 数据库健康检查（真正创建数据库连接）
async def check_database() -> None:
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))
    logger.info("数据库连接池初始化成功")
