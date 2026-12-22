from decimal import Decimal

from fastapi.encoders import jsonable_encoder
from langchain.tools import tool

from app.agents.clause_recovery import retrieve_clause_with_recovery
from app.infra.database import AsyncSessionFactory
from app.modules.product.models import Product
from app.modules.product.service import ProductService

#（1）大模型（LLM）思考 → 输出工具调用请求（JSON格式：工具名、参数）
#   LLM 不会直接回答，它输出**工具调用消息（AIMessage 带 tool_calls）**，结构类似：
    #```
    #AIMessage(
    #    content="",
    #    tool_calls=[
    #        {
    #            "name": "query_candidate_products",
    #            "args": {
    #                "categories": ["medical", "critical_illness"],
    #                "premium_min": Decimal("3000"),
    #                "limit_per_category": 3
    #            },
    #            "id": "call_001"
    #        }
    #    ]
    #)
    #```
#（2）→ LangGraph 解析这个工具调用
#（3）→ 找到同名 @tool 函数，把参数解析、传给函数
   #`@tool` 装饰器底层做的事情：
    #- 读取函数签名、读取 docstring、读取参数注解
    #- 自动生成这个工具的 **JSON Schema**（函数名字、描述、每个参数的类型、说明）
    #- 包装成一个 `Tool` 对象，交给 graph
#（4）→ 执行你的 async 工具函数
    #LangGraph 里一般有一个 `tools` 节点（工具节点）：
    #- 收到上面这条带 `tool_calls` 的 AIMessage
    #- 循环每一个 tool_call
    #- 根据 `name` 找到你定义的 `query_candidate_products` 这个 async tool
    #- 把 `args` 解包，传给函数：
    #```
    # 伪代码
    #tool = get_tool_by_name("query_candidate_products")
    #result = await tool.ainvoke(
    #   {
    #        "categories": ["medical", "critical_illness"],
    #        "premium_min": Decimal("3000"),
    #        "limit_per_category": 3
    #    }
    #)
    #```
#（5）→ 拿到返回值，包装成 ToolMessage
#  工具执行完拿到返回值（字典列表），LangGraph 自动生成 `ToolMessage`：
    #```
    #ToolMessage(
    #    content=json.dumps(返回的产品列表字典),
    #    tool_call_id="call_001" # 和刚才LLM的tool_call的id一一对应！非常关键
    #)
    #然后把这个 ToolMessage 丢回给 LLM。
    #现在消息队列变成：
        #1. HumanMessage：用户提问
        #2. AIMessage (tool_calls=[...])：LLM 请求调用工具
     #3. ToolMessage：工具执行结果
#（6）→ 把 ToolMessage 塞回给大模型，大模型继续整理回答
     #LLM 读取 ToolMessage 里面的产品数据，整理成自然语言回复给用户。
    
@tool
async def query_candidate_products(
        categories: list[str],
        premium_min: Decimal | None = None,
        #这里的不一定固定为5，因为调用是有ai分析，它可以自己第二次改变这个值
        limit_per_category: int = 5
):
    """根据险种和保费条件查询可用于推荐的候选保险产品，当用户咨询具体保险产品或需要保险产品推荐时使用

    Args:
        categories:产品分类列表，可选值为 medical, critical_illness, life, accident
        premium_min: 最低保费上限，可选参数，只返回保费小于该值的产品
        limit_per_category: 每个险种最多返回的产品数量，可选参数，默认值 5
    """
    async with AsyncSessionFactory() as session:
        # 初始化service（session是因为之前的get_session函数是在业务层，这里的agent拿不到
        # 再用很麻烦只能自己手动创建）
        service = ProductService(session)

        products: list[Product] = await service.list_candidates(categories, premium_min, limit_per_category)
        #使用fastapi的函数将product对象转化为json格式
        return jsonable_encoder(products)
    
#调用rag进行保险条款检索增强
@tool
async def retrieve_insurance_clause(
        query: str,
        k: int = 5,
        product_id: int | None = None,
        product_name: str | None = None,
) -> list[str] | str:
    """核对保险产品后检索条款，同一调用只查一款产品，证据不足时自动补搜一轮。

    Args:
        query: 直接用于检索的独立条款问题，保留需要查询的责任、条件等限定信息
        k: 返回的文档数量，默认 5
        product_id: 仅在已通过商品查询确认该款产品 ID 时传入
        product_name: 优先使用商城名、条款名或能明确指向产品的简称，同时传入 ID 时以名称解析为准
    """
    search_query = query.strip()
    if not search_query:
        return "请说明您想了解哪一项条款。"

    async with AsyncSessionFactory() as session:
        products = await ProductService(session).find_clause_products(product_name, product_id)

    if not products:
        return "未能确认您要查询的产品。请提供商城全名或完整条款名称。"
    if len(products) > 1:
        names = "、".join(product.name for product in products)
        return f"匹配到多款产品：{names}。请先确认具体是哪一款。"

    from app.rag import retriever

    product = products[0]
    chunks = await retrieve_clause_with_recovery(
        retriever.retrieve, search_query, k, product.id, product.name
    )
    if isinstance(chunks, str):
        return chunks

    #手动转化为json格式，返回包括章节路径帮助回答
    results = [
        f"section_path: {chunk.section_path}\n content: {chunk.content}"
        for chunk in chunks
    ]

    return results













