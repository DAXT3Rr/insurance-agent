import re
import unicodedata

from sqlalchemy.ext.asyncio import AsyncSession
from decimal import Decimal
from app.modules.product.models import Product
from app.modules.product.repository import ProductRepository


def _normalize_clause_product_name(name: str) -> str:
    name = unicodedata.normalize("NFKC", name).strip().casefold()
    name = name.removesuffix(".pdf").removesuffix("条款")
    name = name.replace("重大疾病保险", "重疾险")
    name = name.replace("医疗保险", "医疗").replace("医疗险", "医疗")
    return re.sub(r"[\W_]+", "", name)


#封装查询，
#`ProductService` 是**业务逻辑层**，负责处理与保险产品相关的业务逻辑。
#即对 `ProductRepository` 的调用，提供给路由层使用。

#- `ChatService.chat()`：**是接口业务方法，接收前端发过来的请求体对象 `ChatRequest`（Pydantic 入参），内部跑 agent 流式对话**
#- `ProductService.list_candidates()和list_products`：**只是内部查询逻辑，只管返回数据库 ORM 实体 `Product`，不负责构造返回给前端的响应对象**；`ProductResponse` 的转换放在路由那一层。
#区别在于：
#1. 产品和会话接口：入参简单，就是一组筛选条件，适合直接散开传；你们项目选择把 DTO 转换放在路由；
#2. 聊天接口：入参是一组强关联的对话信息（thread_id + message），适合封装成 `ChatRequest` 一次性传进来，路由校验完直接交给 service。

class ProductService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.repository = ProductRepository(session)

    async def list_products(
            self,
            category: str | None = None
    ) -> list[Product]:
        return await self.repository.query_by_category(category)

    async def find_clause_products(
            self,
            product_name: str | None = None,
            product_id: int | None = None,
    ) -> list[Product]:
        if not product_name or not product_name.strip():
            if product_id is None or product_id <= 0:
                return []
            product = await self.repository.get_by_id(product_id)
            return [product] if product is not None else []

        lookup = _normalize_clause_product_name(product_name)
        if not lookup:
            return []

        names = [
            (
                product,
                _normalize_clause_product_name(product.name),
                _normalize_clause_product_name(product.clause_name),
            )
            for product in await self.repository.list_clause_products()
        ]
        exact_names = [product for product, name, _ in names if lookup == name]
        exact_clauses = [product for product, _, clause in names if lookup == clause]
        document_name = unicodedata.normalize("NFKC", product_name).strip().casefold()
        if exact_clauses and document_name.endswith((".pdf", "条款")):
            return exact_clauses
        if exact_names or exact_clauses:
            return exact_names or exact_clauses

        # 很短的词通常只是险种，不能据此确认具体产品。
        lookup = lookup.replace("互联网", "")
        if len(lookup) < 4:
            return []
        return [
            product for product, name, clause in names
            if lookup in name.replace("互联网", "") or lookup in clause.replace("互联网", "")
        ]
#封装候选查询
#agent后面需要得到用户的意向产品列表，前端传过来一个意向产品类别列表，后端根据类别列表查询每个类别下的意向产品列表，返回给前端
#先查询符合条件的产品列表，然后再根据前端传过来的意向产品类别列表，按类别分组返回给前端
#如：
#SELECT * FROM products
#WHERE category = 'life' AND status = 'active' AND min_premium < premium_min LIMIT 5
#SELECT * FROM products
#WHERE category = 'medical' AND status = 'active' AND min_premium < premium_min LIMIT 5


    async def list_candidates(
            self,
            categories: list[str],
            premium_min: Decimal | None,
            limit_per_category:int,
    ) -> list[Product]:
        return await self.repository.find_candidates(
            categories,
            premium_min,
            limit_per_category
        )
