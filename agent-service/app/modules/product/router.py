from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.infra.database import get_session
from app.modules.product.models import Product
from app.modules.product.schemas import ProductResponse
from app.modules.product.service import ProductService

#*************************执行流程***********************************
#1. 前端请求：`GET /api/v1/products?category=medical`
#2. FastAPI 匹配到这条 `@router.get("")` 路由（路径对上）
#3. 看到函数参数 `category: str | None = None`：
#    注意：`?category=medical` 是**查询参数**，不属于路径部分，不参与路由匹配。路由只看 `?` 之前的路径。
#        一句话：路由匹配只看路径，问号后面的 query 参数是另外单独解析、赋值给函数参数的。
#   - 没有写在路径里、也没有用 `Body`，FastAPI 自动把它识别成 **Query 查询参数**
#   - 从 URL `?` 后面解析出 `category=medical`，自动转成字符串，赋值给变量 `category`
#4. 然后把 `category` 传给 `service.list_products(category)`，继续走查询逻辑

#如果前端不传 `?category=medical`，`category` 就等于默认值 `None`。

#补充对比：

#- 如果写成 `@router.get("/{category}")`，那就是路径参数，对应 `/api/v1/products/medical`
#- 如果是 POST，一般是放在 JSON 请求体，要用 Pydantic Schema 接收

#简单一句话：**是的，FastAPI 自动解析 query 参数，自动赋值给这个函数参数。**
#***************************************************************************************



#`APIRouter` 是 FastAPI 的**路由分组工具**。
#你可以把它理解成「子路由蓝图」：
#- `FastAPI()` 是根大应用 `app`
#- `APIRouter` 是一小块一小块的路由集合，按模块拆分（product、user、chat 各一个 router）
#- 最后把这个 router 挂载到主 app 上，方便分文件管理，不会全部堆在 `main.py`
#- **`prefix="/api/v1/products"`**：这个路由下所有接口的**公共前缀**
#        - `@router.get("")` → 完整地址：`/api/v1/products`
#        - `@router.get("/candidates")` → 完整地址：`/api/v1/products/candidates`
#- **`tags=["products"]`**：给接口打标签，在 `/docs` 文档页面上分组展示，文档里会出现一个 `products` 分组
router = APIRouter(prefix="/api/v1/products", tags=["products"])

# 统一使用获取service函数进行依赖注入，取得 product文件夹里的ProductService 实例
async def get_product_service(
        session: AsyncSession = Depends(get_session)
)->ProductService:
    return ProductService(session)

#和 `@app.get` 用法几乎一样，只是它属于这个子路由。**给这个子路由注册一个 GET 接口**。
#这里第一个参数写 `""`（空字符串）：拼接之后路径就是 `prefix + ""` → `/api/v1/products`

#FastAPI 有好几个独立渠道拿前端传来的数据，路径参数只是其中一种。
#一共这几类，分开来源：
#1. **路径参数 Path**：`/threads/{thread_id}`，从 URL 路径里拿
#2. **查询参数 Query**：`/threads?thread_id=xxx`，在 `?` 后面
#3. **请求体 Body**：JSON /form-data，给 Pydantic 模型
#4. **请求头 Header**：`Authorization`、`X-User-Id` 这类
#5. **Cookie**：Cookie 里的值

#举例对比：
#
#```
# 方式1：路径参数
#@router.patch("/threads/{thread_id}")
#async def f(thread_id: UUID):
#    ...

# 方式2：查询参数
#@router.patch("/threads")
#async def f(thread_id: UUID = Query()):
#    # 地址：PATCH /threads?thread_id=xxx
#    ...

# 方式3：放在 JSON body 里面
# (比如chat直接封装到一个类里就行，
# pydantic会根据前端的json自动创建这个继承basemodel的子类实例并根据你类的定义与json数据进行校验，
# 你通过这个实例就可以取数据)
#tips：一个路由函数**默认只能有一个 “自动绑定 body” 的 Pydantic 参数**
#class RenameSchema(BaseModel):
#    thread_id: UUID
#    title: str

#@router.patch("/threads")
#async def f(req: RenameSchema):
    # body: {"thread_id":"uuid...", "title":"新名字"}
#    ...

# 方式4：Header 里面传
#@router.patch("/threads")
#async def f(thread_id: UUID | None = Header(default=None)):
#    ...
#```

#只是 REST 规范习惯：

#- 资源标识（`thread_id`、`product_id`）优先放路径；
#- 过滤条件放 query；
#- 要修改 / 新增的内容放 body。


#response_model=list[ProductResponse]告诉 FastAPI 两件事：
    #1. **返回出去的 JSON，要符合 `list[ProductResponse]` 的结构**
        #也就是：一个数组，数组里面每一项都遵守 `ProductResponse` 这个 Pydantic 模型的字段、类型、是否可空的规则。
    #2. 自动校验、过滤字段，并且在 `/docs` 文档上展示这个返回结构。

#service: ProductService = Depends(get_product_service)：
# 依赖注入（Dependency Injection，简称 DI）是一种工程化的代码设计模式，核心一句话：
#> **你需要用到的对象（依赖），不用自己手动创建，由框架自动生成并传入函数**。
    #用了 `Depends`，FastAPI 自动帮你跑完这一整套流程，直接把现成的 `service` 送到函数参数里。
#`Depends(get_product_service)`：对 FastAPI 说：
    #> 这个参数不要让调用方传，你去执行 `get_product_service` 这个函数，把它的返回结果拿过来，赋值给 `service`。


@router.get("", response_model=list[ProductResponse])
async def list_products(
        category: str | None = None,
        ##depend实现依赖注入（为了注入session）
        service: ProductService = Depends(get_product_service)
) -> list[ProductResponse]:
    products = await service.list_products(category)
    res = []
    for product in products:
        #***************额外知识******************************************
        #这里从数据库返回的已经是一个product对象列表（orm对象，通过all()封装成列表了），fastapi会自动转为list[ProductResponse]，其他框架不会，
        #**FastAPI `response_model` 自动序列化（你现在走的这条路）**
        #- 它底层逻辑：拿到返回值（ORM 对象），**尝试读取对象的属性**，直接组装成字典，再喂给 Schema 做校验
        #- 它**不是走 `model_validate(orm_obj)`**！
        #- 只要 ORM 对象上刚好有和 Schema 同名的属性（`id,title,created_at,updated_at`），它就能读到，**不需要 `from_attributes=True`**
        # Schema 没有 from_attributes=True 的流程：
        # （1）后端路由返回 ORM 对象
        # （2）因为声明了 response_model，进入 FastAPI 响应序列化流水线
        # （3）FastAPI 的 jsonable_encoder 读取 ORM 对象属性，拼成 Python dict
        # （4）Pydantic 拿这个 dict，对照 Schema 规则做校验、过滤掉Schema未声明的字段
        #      👉 重点：这里【不会生成 Schema 实例】
        #      👉 只有开启 from_attributes=True + model_validate，才会生成Schema实例
        # （5）校验合格之后，FastAPI（Starlette）把这个 dict 转成 JSON 字符串，返回前端
        #- **Pydantic 管：模型实例 ↔ Python 字典**
        #- **FastAPI (Starlette) 管：Python 字典 ↔ JSON 字符串**

        # 所以其他框架需要将schemas的ProductResponse与model层的Product两个类进行转换，
        # 需要在schemas的ProductResponse类中添加model_config = ConfigDict(from_attributes=True)配置，
        #     告诉pydantic可以从ORM对象中读取属性
        # 用pydantic里的model_validate
        #tips：所以为了转换，所有schemas的类都需要添加model_config = ConfigDict(from_attributes=True)配置
        #为了方便，所以在所有schemas里可以继承一个有model_config = ConfigDict(from_attributes=True)配置的基类
        #可以卸载common文件夹里的schemas.py里创建一个BaseSchema类，所有schemas的类都继承这个BaseSchema类
        # Schema 开启 from_attributes=True 的流程：
        # （1）后端路由返回 ORM 对象
        # （2）FastAPI 调用 Schema.model_validate(orm_obj)
        # （3）Pydantic 生成 Schema 实例
        # （4）Pydantic 执行 schema.model_dump()，实例转为 dict
        # （5）FastAPI（Starlette）把 dict 转为 JSON 字符串，返回前端     
        #***************额外知识******************************************
        #也可以直接返回不用res

        #**后端返回的是 Pydantic Schema 对象（Python 实例），不是直接 JSON；
        # FastAPI 自动帮你把这个 Schema 序列化成 JSON 发给前端，前端收到的永远是 JSON 字符串。**

        res.append(ProductResponse.model_validate(product))
    return res

#agent后面需要得到用户的意向产品列表，前端传过来一个意向产品类别列表，后端根据类别列表查询每个类别下的意向产品列表，返回给前端
#先查询符合条件的产品列表，然后再根据前端传过来的意向产品类别列表，按类别分组返回给前端
#示例请求：
#```
#GET /candidates?categories=重疾险&categories=医疗险&premium_min=300&limit_per_category=5
#```
#- `categories` 传多个值，FastAPI 自动组装成 `["重疾险", "医疗险"]`
#- `premium_min` → `300`
#- `limit_per_category` → `5`；不传就用默认值 `5`

@router.get("/candidates", response_model=list[ProductResponse])
async def list_candidates(
        categories: list[str] = Query(min_length=1),
        premium_min: Decimal | None = None,
        limit_per_category: int = 5,
        service: ProductService = Depends(get_product_service),
)->list[ProductResponse]:
    products =  await service.list_candidates(
        categories=categories,
        premium_min=premium_min,
        limit_per_category=limit_per_category,
    )
    #也可以直接返回不用res
    res = []
    for product in products:
        res.append(ProductResponse.model_validate(product))
    return res