from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

### 1. `ChatThreadCreate` 的定位：「创建请求入参schemas」

#它描述的是**前端调用「新建会话」接口时，需要传给后端什么数据**。
#- `id` 是**后端自动生成**的主键，不由前端传入
#- `user_id` 是从登录态里取的，也不由前端传
#- 前端只需要决定会话的标题，甚至标题都有默认值（`"新会话"`）
#对应到 ORM 层，`id` 字段配置了 `default=uuid4`，创建对象时会自动生成唯一 ID，完全不需要调用方提供：

### 2. 响应 Schema 里是包含 `id` 的
   #你代码里的 `ChatThreadResponse` 就包含了 `id`、`created_at`、`updated_at`：
   #因为**返回给前端的时候，必须带上 id**，前端后续发消息、查历史，都要用这个会话 ID。
### 通俗类比
    #你去酒店开房：
       #- 你只需要出示身份证、说要什么房型（对应 `ChatThreadCreate` 里的 `title`）
       #- 房间号（对应 `id`）是酒店自动分配的，不是你自己指定的
        #- 办完入住，酒店会把房间号告诉你（对应 `ChatThreadResponse` 里返回 `id`）
class ChatThreadCreate(BaseModel):
    """新增会话schema"""
    #`ield` 是 Pydantic 提供的**字段配置工具**，用来给 Schema 字段补充**校验规则、默认值、说明、别名**等额外属性。
    title: str = Field(
        default="新会话",
        min_length=1,
        max_length=200
    )
    #字段校验防止传入title为空格的情况
    #`@field_validator` 是 Pydantic 提供的**字段级自定义校验装饰器**，用来补充 `Field` 覆盖不到的复杂处理逻辑（比如格式化、自定义规则、数据清洗）。
    #### 再讲 `@classmethod`：类方法装饰器把函数标记为类方法，让 Pydantic 在还没创建模型实例时就能调用它，是校验器的语法要求。
        #### 1. 为什么必须加
            #字段校验器执行的时候，**Pydantic 还没有创建模型实例**（还在参数校验阶段，对象还没生成），所以这个函数不能是普通的实例方法（需要 `self`），必须是**类方法**—— 直接通过类本身就能调用，不需要先实例化对象。
        ##### 补充：为什么参数里写 `cls`
            #这是类方法的规范写法，`cls` 就是 `ChatThreadCreate` 类本身。大多数简单校验场景不会用到 `cls`，但语法上必须保留这个参数。
    #在新版 Pydantic（v2）里分清楚：1. **`@field_validator` 常规情况：不再强制要求 `@classmethod`！**
    @field_validator("title", mode="before")
    @classmethod
    def normalize_title(cls, value: str):
        return value.strip()
    
#真实会话的schemas    
#user_id: UUID = Field(..., description="用户ID")  # 这个字段不由前端传入，由后端从登录态里取，敏感字段
class ChatThreadResponse(BaseModel):
    """会话响应"""
    id: UUID
    title: str
    created_at: datetime
    updated_at: datetime

class ChatMessageResponse(BaseModel):
    """历史消息"""
    role: Literal["user", "assistant"]
    content: str
#绘画历史schemas，messages用ChatMessageResponse类包装
class ChatHistoryResponse(BaseModel):
    """会话历史响应模型"""
    thread_id: UUID
    messages: list[ChatMessageResponse]
