from langchain_milvus import Milvus
from pymilvus import Function, FunctionType
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.infra.database import AsyncSessionFactory
from .repository import ParentChunkRepository

#向量检索完以后重新rerank去除加入上下文的文段
#利用模型进行重排（还可以rff和权重）
def create_cross_encoder_ranker(queries: list[str]):
    return Function(
        name="dashscope_semantic_ranker",
        input_field_names=["text"],
        function_type=FunctionType.RERANK,
        params={
            "reranker":"model",
            "provider": "ali",
            "endpoint": settings.rag.reranker_endpoint,
            "model_name": settings.rag.reranker_model,
            "queries": queries,
            "max_client_batch_size": 5,
        }
    )

#传入milvus实例
class ParentChunkRetriever:
    def __init__(
            self,
            vector_store: Milvus,
    ):
        #milvus实例
        self.vector_store = vector_store
    #向量检索
    async def retrieve(
            self,
            query: str,
            k : int,
            product_id: int,
    ):
        #带a是异步
        #查询出子块
        child_chunks = await self.vector_store.asimilarity_search(
            query,
            #rerank后选的值
            k,
            #稠密和稀疏初步向量筛选的值
            fetch_k=10,
            #进行产品指定，不然每个产品都有条款就会混乱
            expr=f"product_id == {product_id}",
            #rerank重排器
            reranker=create_cross_encoder_ranker([query])
        )
        
        #重复的父块利用字典去重，set也可以但是会打乱顺序
        parent_ids = dict.fromkeys([
            #父亲id和产品id在metadata里
            child_chunk.metadata.get("parent_id")
            for child_chunk in child_chunks
        ])
        #非空检查
        if not parent_ids:
            return []
        
        #根据查询的子块的id对父块进行查询
        async with AsyncSessionFactory() as session:
            repo = ParentChunkRepository(session)
            parents = await repo.query_by_ids(parent_ids)

        #按照检索排名进行排序
        #直接查询返回的是由数据库主键id排序，不是父id排序，就会打乱，不是按照得分排序
        #但是parent_ids是按照排名顺序的，所以做一个字典，
        # 按照parent_ids列表便利存入就行，值就是父块
        #把parents变成一个字典，key为if 值为parents
        parent_id_dict = {
            #搜出来的id是uuid所以这里要先转为str
            str(parent.id): parent
            for parent in parents
        }
        #遍历parents_ids，逐一找到parent放到表中
        parent_chunks = [
            parent_id_dict.get(id)
            for id in parent_ids
        ]

        return parent_chunks