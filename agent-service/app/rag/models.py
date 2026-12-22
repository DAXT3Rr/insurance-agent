from uuid import UUID

from sqlalchemy import BigInteger, String, Text, ARRAY
from sqlalchemy.orm import mapped_column, Mapped
from sqlalchemy.dialects.postgresql import UUID as PG_UUID

from app.common.models import Base, CreateAtMixin

#父子切分，因为条款很大，直接切分可能会断开上下文，所以做父子切分，
# 父块为一个大块，子块为大块里的小块，
# 父块不需要检索直接放入数据库里
# 子块放入milvus里用于检索，同时子块里会带有父块id，检索到了以后拿父块id在数据库里找

# 子块结构（带产品id）
#先说子块，用于向量检索，所以字段非常简单：
#- id：子块的唯一标识
#- parent_id：子块所属的父块id
#- content：子块内容，用来生成稀疏和稠密向量的
#- product_id：条款片段所属的产品id
# （假设不同产品都有条款，用户检索产品1的条款，结构返回产品2的条款，所以这里需要设置产品的id作为识别）

#父块结构
#父块保存在数据库，需要有完整的内容，作用有两个：
#- 一方面是把文档片段内容给LLM，让它生成答案。
#- 另一方面是保留文档片段所属的保险条款信息，用于展示RAG的检索来源，让结果更可信。
#- id：父块的唯一标识
#- content：父块内容，是完整的条款章节信息
#(id用于数据库检索和content用于加入用户提问上下文)
#- product_id：条款片段所属的产品id
#- clause_name：条款名称
#- section_path：章节路径
#(产品id、条款名称和章节路径，为了在agent回复的进行标明来源文档，且可以点击打开展示具体内容增加可信度)

class ParentChunk(Base, CreateAtMixin):
    """父知识块"""
    __tablename__ = "parent_chunks"

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
    )

    product_id: Mapped[int] = mapped_column(BigInteger)

    clause_name: Mapped[str] = mapped_column(String(300))

    section_path: Mapped[list[str]] = mapped_column(
        ARRAY(Text),
        default=list,
    )

    content: Mapped[str] = mapped_column(Text)