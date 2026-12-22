from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, Request
from starlette.responses import JSONResponse

from app.core.config import settings
from app.core.exceptions import ApplicationError
from app.core.logging import configure_logging, get_logger
from app.modules.chat_threads.router import router as chat_threads_router
from app.modules.chat.router import router as chat_router
from app.modules.product.router import router as product_router
from app.modules.user.router import router as user_router

#导入settting的时候已经自动加载了.env文件里的环境变量
# 日志配置
configure_logging(settings.logging.level)
# 获取日志记录器
logger = get_logger(__name__)

# 初始化生命周期钩子
@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("项目正在初始化")
    #导入**`database.py` 的时候**，已经创建了全局唯一的异步数据库引擎和连接池
    from app.infra.database import check_database, close_database
    from app.infra.checkpointer import init_checkpointer, close_checkpointer
    from app.agents.orchestrator import init_insurance_agent
    #导入这个rag包自动导入init里的函数创建rag模块，实现自动初始化rag
    from app.rag import close_rag
    try:
        # 导入数据库管理函数，完成初始化
        #**`lifespan` 启动流程里执行 `await check_database()`**- 这里才会真正去拿连接：连接池尝试分配 / 新建一条物理连接，和数据库建立 TCP，执行 `SELECT 1`；
        #- 这一步是**第一次真实打通数据库**，验证数据库连通性；
        #- 这条连接之后归还到连接池，后续接口请求可以复用。
        await check_database()
        # 初始化checkpointer，
        # 前面业务数据库因为导入**`database.py` 的时候**，
        # 已经创建了全局唯一的异步数据库引擎和连接池，不需要实例化，直接传入即可
        #******************注意！！！！！！********************
        #checkpointer的连接池在windows下必须用SelectorEventLoop，
        # 否则psycopg无法连接，所以需要在最下面的uvicorn.run里指定loop=SelectorEventLoop
        #******************注意！！！！！！********************
        check_pointer = await init_checkpointer()
        #创建多agent实例
        #checkpoint传到agent里的orchestrator（多agent）里，
        # init_insurance_agent里会调用init_insurance_advisor,
        # 同时在init_insurance_agent用到checkpointer

        #`app.state` 就是 FastAPI 应用实例 `app` 自带的一个**用来存放全局共享数据的容器**，
        # 本质是一个普通对象，你可以往上面挂载任意属性，
        # 目的：这里挂载是为了在chat和chatthread的router里
        #    引入生成fastapi实例自动生成的request实例（也能用state）从而调用这里挂载的agent。
        # 将agent保存在app（fastapi实例）以便chat和chatthread的router调用
        ######`app.state.agent`：**整个服务一份，所有请求共享**，适合这种编译好的 LangGraph 图；
        app.state.agent = await init_insurance_agent(check_pointer)
        yield
    finally:
        # 关闭rag，线管rag再关数据库，因为rag用到数据库
        close_rag()
        # 关闭业务和checkpointer的数据库连接池
        await close_database()
        await close_checkpointer()


# 初始化 FastAPI
#***********！！！！注意！！！！！！！！！！！********
#在初始化fastapi的时候会自动生成一个requestfastapi的父类）实例，
#上面生命周期里将agent挂载到app的公共变量satate中，
#这个request就可以从公共变量state中取得挂载的agent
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

app = FastAPI(
    title=settings.app.name,
    debug=settings.app.debug,
    lifespan=lifespan
)

# 注册路由
app.include_router(product_router)
app.include_router(user_router)
app.include_router(chat_threads_router)
app.include_router(chat_router)

# 测试接口
#收到get请求（/healthy）后，运行healthy函数，返回一个字典，表示服务健康状态
@app.get("/healthy", summary="健康监测接口")
async def healthy() -> dict[str, str]:
    logger.info("健康监测接口正常调用")
    return {"status":"ok"}

#fastapi里的全局统一异常处理
# 异常处理通用函数router里接收到非法请求抛出传递到fastapi的异常处理函数，返回json格式的错误信息
#因为有不同的异常类型，所有异常都继承自ApplicationError，统一处理，从类里取出异常状态码
@app.exception_handler(ApplicationError)
def handle_exception(request: Request, exc: ApplicationError):
    logger.error(f"处理异常，请求路径{request.url}，异常信息：{exc}")
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "code":exc.code,
            "message":exc.message,
        }
    )


if __name__ == "__main__":
    import sys
    uvicorn.run(
        "app.main:app",
        host=settings.app.host,
        port=settings.app.port,
        reload=False,
        # Windows 下必须用 SelectorEventLoop，否则 psycopg 无法连接
        #******************注意！！！！！！********************
                #checkpointer的连接池在windows下必须用SelectorEventLoop，
                # 否则psycopg无法连接，所以需要在最下面的uvicorn.run里指定loop=SelectorEventLoop
        #******************注意！！！！！！********************
        loop=(
            "asyncio:SelectorEventLoop"
            if sys.platform == "win32"
            else "auto"
        )
    )
