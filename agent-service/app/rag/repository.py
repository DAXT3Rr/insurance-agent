from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.rag.models import ParentChunk


class ParentChunkRepository:
    def __init__(self, session: AsyncSession):
        self.session = session
    #批量加入切分父块
    def add_all(
            self,
            parent_chunks: list[ParentChunk],
    ):
        self.session.add_all(parent_chunks)
    #根据产品id删除切分父块
    async def delete_by_product(
            self,
            product_id
    ):
        await self.session.execute(
            delete(ParentChunk)
            .where(ParentChunk.product_id == product_id)
        )
    #根据父块id查询出父块
    async def query_by_ids(
            self,
            ids: list[str]
    ):
        result =  await self.session.scalars(
            select(ParentChunk)
            .where(ParentChunk.id.in_(ids))
        )
        return result.all()