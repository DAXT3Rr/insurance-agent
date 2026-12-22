from datetime import datetime

from sqlalchemy import DateTime, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    def __repr__(self) -> str:
        #通用的repr函数，用于控制台输出对象信息
        #`__repr__` 的作用就是自定义打印格式，方便调试看数据，自动格式化时间、过滤掉内部私有属性。
        cls_name = self.__class__.__name__
        attrs = {}
        for key, val in vars(self).items():
            if key.startswith("_"):
                continue
            if isinstance(val, datetime):
                attrs[key] = val.strftime("%Y-%m-%d %H:%M:%S")
            else:
                attrs[key] = val
        return f"{cls_name}({attrs})"

#声明式 ORM（Declarative ORM）是 **SQLAlchemy 里实现 ORM 的主流写法**。
#### 1. 核心思想
#**用「声明一个 Python 类」的方式，同时定义「表结构」和「对象模型」**。
#你只需要：
#1. 定义一个基类（继承 `DeclarativeBase`）
#2. 写一个类继承这个基类
#3. 用 `Mapped[] + mapped_column` 声明每个字段
#SQLAlchemy 自动帮你完成：类 ↔ 表 的映射，不用你手动写表定义、手动做数据转换。


#混合类，通用时间戳
class CreateAtMixin:
    #用 `Mapped[] + mapped_column` 
    # 把 Python 类属性和数据库表的列一一对应起来。
    #`Mapped[X]`Python 侧的声明 就相当于声明「这是一个数据库列，Python 代码里用 X 类型操作它」。
    #`mapped_column(...)`数据库侧的定义 是用来**定义列的详细规则**的函数，等价于老版本的 `Column()`，是 SQLAlchemy 2.0 标准写法。
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        #### `server_default=func.now()`
        #**插入数据时，由数据库自动生成默认值**。
        #- `func.now()` 对应 SQL 里的 `NOW()` 函数，由数据库服务器计算当前时间
        server_default=func.now()
    )

class UpdateAtMixin:
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        #### `onupdate=func.now()`
        #**每次更新这条记录时，数据库自动把这个字段刷新为当前时间**。
        onupdate=func.now()
    )