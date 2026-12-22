from decimal import Decimal

from pydantic import BaseModel, ConfigDict, field_validator

#`Product` 模块目前只提供**查询类 GET 接口**，没有「新增 / 修改产品」的写操作接口，所以只需要 `ProductResponse`（响应 Schema），暂时不需要 `ProductCreate`（请求 Schema）。
#所以我自己的代码里不需要生成这个scheams实例，但是需要定义声明，作为fastapi校验前端传来的数据和后端返回的数据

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

# Schema 没有 from_attributes=True 的流程：
# （1）后端路由返回 ORM 对象
# （2）因为声明了 response_model，进入 FastAPI 响应序列化流水线
# （3）FastAPI 的 jsonable_encoder 读取 ORM 对象属性，拼成 Python dict
# （4）Pydantic 拿这个 dict，对照 Schema 规则做校验、过滤掉Schema未声明的字段
#      👉 重点：这里【不会生成 Schema 实例】
#      👉 只有开启 from_attributes=True + model_validate，才会生成Schema实例
# （5）校验合格之后，FastAPI（Starlette）把这个 dict 转成 JSON 字符串，返回前端

# Schema 开启 from_attributes=True 的流程：
        # （1）后端路由返回 ORM 对象
        # （2）FastAPI 调用 Schema.model_validate(orm_obj)
        # （3）Pydantic 生成 Schema 实例
        # （4）Pydantic 执行 schema.model_dump()，实例转为 dict
        # （5）FastAPI（Starlette）把 dict 转为 JSON 字符串，返回前端    
        #  
# - 校验失败一般是服务端问题，不是 422。


#如会话里的schemas入参校验：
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
                #- 校验全部通过，返回这个模型实例
                #    （`req` 就是 `ChatThreadCreate` 的实例对象，是 Pydantic 帮你把前端传的 JSON 校验之后造出来的。），给你的函数使用；
                #- 校验失败，直接返回 422，你的 `rename` 函数不会跑。
        ##！！！前端给 JSON → FastAPI 转成字典 → 按你写的 `BaseModel` 子类规则校验字典 → 生成模型实例给函数。！！！！



### `schemas.py` 里的 Schema 模型（Pydantic）

#- **Schema：你可以不手动 new，但框架会拿它作为规则
# （如：@router.patch("/{thread_id}", response_model=ChatThreadResponse)里），内部做转换和校验；**
#- 就算不手动 new，这个类也不能删掉，它是契约、校验规则、文档来源。

#- **定位**：接口的数据传输对象（DTO），面向前端 / 调用方
#- **职责**：定义 API 的**请求参数格式**和**响应返回格式**，做参数校验、字段筛选、数据格式化
#- **特点**：只包含接口需要的字段，可以和数据库表不一致，甚至可以组合多个表的数据
## 为什么有了 ORM 还必须要有 Schema

### 1. 字段筛选：只对外暴露必要数据，避免敏感信息泄露
#数据库表通常会包含很多内部字段（比如创建时间、更新时间、删除标记、密码哈希、内部状态码等），这些不应该返回给前端。
#Schema 可以精确控制返回哪些字段：

### 2. 输入校验：在进入业务逻辑前就拦住非法参数
#前端传过来的参数，Pydantic 会自动校验类型、格式、长度、取值范围，不符合直接返回 422 错误，不用等到操作数据库才发现问题。

###3. 空值与格式兼容：避免数据库 NULL 导致接口 500

### 4. 解耦：数据库和接口互不绑定，方便维护
#如果没有 Schema，直接把 ORM 对象返回给前端，会出现两个问题：
    #- 数据库加一个内部字段，前端就会多收到一个字段，可能造成兼容问题
    #- 前端需要一个新的组合字段，就得改数据库表结构
#有了 Schema 之后：
    #- 数据库表结构调整，只要 Schema 不变，接口就不受影响
    #- 接口需要新的返回格式，只改 Schema，不用动数据库
#两层完全解耦，迭代更安全。

### 5. 自动生成接口文档
#FastAPI 会根据 Pydantic Schema 自动在 `/docs` 页面生成请求、响应的结构和示例，前端 / 对接方看文档就知道要传什么、会返回什么，不用额外写接口文档。
class ProductResponse(BaseModel):
    """保险产品响应结果

    可空字段与数据库 / ORM 保持一致（image_url、description、highlights 均允许 NULL），
    否则查到空值时会抛 ResponseValidationError 导致 500。
    """
    id: int
    name: str
    clause_name: str
    category: str
    insurer: str
    image_url: str | None
    description: str | None
    min_premium: Decimal | None
    max_premium: Decimal | None
    target_group: str | None
    highlights: list[str] | None
    status: str
    model_config = ConfigDict(from_attributes=True)
    
    #字段校验防止传入highlights为空列表的情况
    @field_validator("highlights", mode="before")
    @classmethod
    def normalize_highlights(cls, value: list[str])-> list[str]:
        return value or []


