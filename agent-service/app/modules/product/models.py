from pydantic import ConfigDict
from sqlalchemy import BigInteger, String, Text, DECIMAL, Numeric, ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.common.models import Base, CreateAtMixin, UpdateAtMixin

### `models.py` 里的 ORM 模型（SQLAlchemy）

#- **定位**：数据库表的映射，面向数据库
#- **职责**：和数据库表一一对应，负责增删改查、事务、数据库级约束（主键、索引、外键、默认值等）
#- **特点**：字段和数据库列完全对应，包含所有数据库字段（比如创建时间、更新时间、内部状态字段等）
class Product(Base, CreateAtMixin, UpdateAtMixin):
    """保险产品"""

    __tablename__ = "products"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    clause_name: Mapped[str] = mapped_column(String(300))
    category: Mapped[str] = mapped_column(String(50))
    insurer: Mapped[str] = mapped_column(String(120))
    image_url: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    min_premium: Mapped[DECIMAL] = mapped_column(Numeric)
    max_premium: Mapped[DECIMAL] = mapped_column(Numeric)
    target_group: Mapped[str | None] = mapped_column(String(300))
    highlights: Mapped[str | None] = mapped_column(ARRAY(Text))
    status: Mapped[str] = mapped_column(
        String(30),
        default="active",
        server_default="active",
    )