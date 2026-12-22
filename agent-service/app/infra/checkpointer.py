from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from app.core.config import settings
from app.core.logging import get_logger

CHECKPOINTER_URL = settings.db.get_checkpointer_url

logger = get_logger(__name__)
#- `SQLAlchemy（业务 ORM）` → 用 `create_async_engine`，是 SQLAlchemy 封装的连接池，
#     给业务表、ORM 增删改查用；
#- `LangGraph AsyncPostgresSaver` → 用 `psycopg_pool.AsyncConnectionPool`，
#     是 psycopg 官方的连接池，专门给 Agent 记忆、checkpoint 用。

#！！！！！checkpoint是langchain利用langgraph的记忆功能，保存每一次对话的快照，会在数据库建立四张表
#是 **LangGraph（不是 LangChain 本体）** 的 Postgres / SQLite 检查点组件自动建的四张表（`AsyncPostgresSaver` 这套）[LangChain ...](https://reference.langchain.com/python/langgraph.checkpoint.postgres/base/MIGRATIONS?f_link_type=f_linkinlinenote&flow_extra=eyJkb2NfcG9zaXRpb24iOjAsImRvY19pZCI6IjZlNzQ2MGFjM2E3NGUxYTYtYjc4NzA3MjkxNDVjZTAwOCIsImlubGluZV9kaXNwbGF5X3Bvc2l0aW9uIjowfQ%3D%3D)：

#1. **`checkpoints`**主快照表，
#   一个 super-step 一行。
#   保存图状态快照、`thread_id`、`checkpoint_id`、
#   父快照 ID（用来链式回溯、时间旅行）、
#   基础元数据；简单 / 小状态放这里。同一个 thread（会话）的历史都串在这里。
#   例子：
#   用户发一句 “帮我查天气”，图跑完一轮 super-step，就新增一行；再发一句，又新增一行，
#   父 ID 指向上一条。你可以拿任意 `checkpoint_id` 回到当时那一步的状态。

#2. **`checkpoint_writes`**节点临时写入表。
#   在一个 super-step 内部，各个 task /node 输出先写在这里；
#   作用：**容错恢复**。同一个 super-step 里 A 节点跑完、B 节点还没跑完就崩了；恢复时 A 已经写在这里，不用重跑 A，只跑剩下的节点。
#   不是最终完整快照，只是 “节点输出增量”。
#   它是**同一个 super-step 内部，各个 task / 节点产出的 pending 写入**，
#   用来做故障恢复：并行节点有的跑完、有的没跑完，崩溃重启时不用重跑已经成功的节点。
#   它是 “步骤内临时写入日志”，不是消息大小分流存储用的缓存。
#   这些 pending 写入最后会在 super-step 结束时合并成完整状态快照。
#   1. 节点执行完成 → 结果写入 `checkpoint_writes`（pending，用于恢复）；
#   2. 整个 super-step 全部跑完、所有 writes 合并应用；
#   3. 生成这一步的完整状态快照：
#      - 按 saver 策略，各个 channel 值 inline 或者写入 `checkpoint_blobs`；
#      - `checkpoints` 写入快照元信息 + 引用；
#   4. 上一步的 `checkpoint_writes` 完成它的使命，不再作为 “当前状态”；后续恢复时框架会按规则合并。

#3. **`checkpoint_blobs`**
#   把体积大、序列化重的 channel 数据单独存成二进制 blob，避免主表 JSON 膨胀、提升读写性能。
#   典型就是长消息列表、大工具返回结果。
    #通过 `thread_id + channel + version` 关联。
    #例子：
    #对话消息列表很长，几十个 AIMessage / HumanMessage，
    # 不塞在 `checkpoints` 里，放到 blob 表。读取快照时框架自动合并回来。
    #- **每个 channel 统一作为独立 blob 存放**，不管长短，checkpoint 主记录只保存引用；
#    - 不是 “先放 writes，攒多了迁移到 blob”：
#   `checkpoint_writes` 是 pending task 输出； 
#   `checkpoint_blobs` 是提交后的 channel 状态存储，二者是两条不同链路。
#   - 场景 A：刚发第一条消息，很短。如果 saver 策略是 “小值 inline”：
#         这条消息直接在 `checkpoints` 的 checkpoint 字段里，不进 blob；
#         如果是按 channel 独立存储策略：哪怕只有一条消息，也会写成 blob；
#   - 场景 B：对话累积很多条消息，消息列表序列化体积很大。
#         此时一般会放到 `checkpoint_blobs`，主表只存引用。

#4. **`checkpoint_migrations`**框架内部表
#   业务代码基本不碰。只记录当前 checkpointer 已经执行过的 schema 迁移版本号，
#   保证升级库版本时自动变更表结构，防止重复执行迁移 SQL。

### 数据来源

#不是单一张表：

#- 索引、快照基础信息在 `checkpoints`；
#- 大的消息 / 状态内容在 `checkpoint_blobs`；
#- 未合并的节点增量在 `checkpoint_writes`；
#- 框架内部版本在 `checkpoint_migrations`。

#每一个快照会包含这次对话以及之前对话的所有信息，这样保存可以回溯到某一次对话
#如果要取当前对话最新的直接取后一条快照即可（保存最近一次对话及其对话历史）
checkpointer_pool = AsyncConnectionPool(
    conninfo=CHECKPOINTER_URL,
    min_size=1,
    max_size=5,
    kwargs={
        "autocommit":True,
        "prepare_threshold": 0,
        "row_factory": dict_row,
    },
    #设置好了还没连接
    open=False,
)
#初始化连接
async def init_checkpointer() -> AsyncPostgresSaver:
    #初始化连接池
    await checkpointer_pool.open()
    await checkpointer_pool.wait()
    # 创建checkpointer实例
    checkpointer = AsyncPostgresSaver(checkpointer_pool)
    #自动在数据库中创建checkpointer表格
    await checkpointer.setup()
    logger.info("checkpointer初始化成功")
    return checkpointer

async def close_checkpointer() -> None:
    await checkpointer_pool.close()
    logger.info("checkpointer连接池关闭")