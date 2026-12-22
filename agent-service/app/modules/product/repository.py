from collections.abc import Sequence
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from .models import Product
#测试中的`async with AsyncSessionFactory() as session:` 是**异步安全地创建并管理数据库会话**的标准写法，用来保证：
#- 自动从连接池获取连接、创建 `AsyncSession`
#- 代码块执行完（哪怕报错），自动关闭会话、归还连接到连接池，不会泄漏资源
#把创建好的 `AsyncSession` 实例赋值给变量 `session`，代码块里就用这个变量操作数据库。


#执行数据库查询的**数据访问层**，负责与数据库交互，封装了对 `Product` 表的增删改查操作。
class ProductRepository:

    def __init__(self, session:AsyncSession):
        self.session = session

    async def get_by_id(self, product_id: int) -> Product | None:
        return await self.session.get(Product, product_id)

    async def list_clause_products(self) -> Sequence[Product]:
        result = await self.session.scalars(
            select(Product)
            .options(load_only(Product.id, Product.name, Product.clause_name))
            .order_by(Product.id)
        )
        return result.all()

    async def query_by_category(self, category: str | None) -> list[Product]:
        #SELECT * FROM "products"
        #WHERE status = 'active'AND category='medical'
        #ORDER BY id ASC
        conditions = [Product.status == 'active',]
        if category:
            conditions.append(Product.category == category)
            #**`scalars()` 是用来把查询结果里的 ORM 对象从「行包装」里提取出来，
            # 直接拿到 `Product` 对象列表**
            #不加 `.scalars()`：得到 `Row` 对象的列表，
                # 每一项都是 SQLAlchemy 的 **`Row` 行对象**，不是 `Product` 对象
                #first_product = rows[0][0]
                    #print(first_product.id, first_product.name)
            #加 `.scalars()`：直接得到 `Product` ORM 对象列表
                #直接像普通对象一样访问属性：
                # for p in products:
                     #print(p.id, p.name, p.category)
        #Product对象实际就是一个orm对象对应数据库里的表，所以直接对对象进行操作就相当于对数据库表进行操作
        result = await self.session.scalars(
            select(Product)
            .where(*conditions)
            .order_by(Product.id.asc())
        )
        #这里的all可以把查到的orm对象封装成一个列表返回，方便后续处理
        return result.all()
    
#agent后面需要得到用户的意向产品列表，前端传过来一个意向产品类别列表，后端根据类别列表查询每个类别下的意向产品列表，返回给前端
#先查询符合条件的产品列表，然后再根据前端传过来的意向产品类别列表，按类别分组返回给前端
#如：
#SELECT * FROM products
#WHERE category = 'life' AND status = 'active' AND min_premium < premium_min LIMIT 5
#SELECT * FROM products
#WHERE category = 'medical' AND status = 'active' AND min_premium < premium_min LIMIT 5

    async def find_candidates(
            self,
            categories: list[str],
            premium_min: Decimal | None,
            limit_per_category:int,
    )->list[Product]:
        candidate_products: list[Product] = []
        #分别进行查询，不同的类别分别查询，最后再合并成一个列表返回
        # 利用字典去重`dict.fromkeys(categories)` 
        # 会拿 `categories` 里面的元素作为 key，字典的 key 天然不重复；
        # 再遍历这个字典，就得到去重，set的话会打乱顺序
        #`dict.fromkeys(iterable, value=None)` 是字典的类方法，用来**用一组 key 批量新建字典**。
        for category in dict.fromkeys(categories):
            conditions = [
                Product.status == "active",
                Product.category == category
            ]
            if premium_min is not None:
                conditions.append(Product.min_premium <= premium_min)
            products = await self.session.scalars(
                select(Product)
                #解包
                .where(*conditions)
                .order_by(
                    #`nullslast()`：把 `NULL` 值排在最后，避免 `min_premium` 为 `NULL` 的产品排在前面
                    Product.min_premium.asc().nullslast(),
                    Product.id.asc()
                )
                .limit(limit_per_category)
            )
            candidate_products.extend(products)
        return candidate_products

    async def query_limited_by_category(
            self,
            category: str,
            premium_min: Decimal | None,
            limit: int,
    )->list[Product]:
        # 使用 conditions 可选查询
        conditions = [
            Product.status == "active",
            Product.category == category,
            ]
        if premium_min is not None:
            conditions.append(Product.min_premium < premium_min)

        products = await self.session.scalars(
            select(Product)
            .where(*conditions)
            .order_by(
                Product.min_premium.asc().nullslast(),
                Product.id.asc(),
            )
            .limit(limit)
        )
        return products.all()
