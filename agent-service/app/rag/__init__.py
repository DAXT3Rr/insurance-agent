from langchain_milvus import Milvus, BM25BuiltInFunction
from langchain_openai import OpenAIEmbeddings

from app.core.config import settings
from app.rag.pipeline import RagPipeline
from app.rag.repository import ParentChunkRepository
from app.rag.retriever import ParentChunkRetriever
#只要导入这个包就自动创建好rag模块，且只有一个就不需要再创建了
#初始化 vector_store
#创建嵌入模型
embeddings = OpenAIEmbeddings(
    model=settings.rag.embedding_model,
    base_url=settings.rag.embedding_base_url,
    api_key=settings.rag.embedding_api_key,
    check_embedding_ctx_length=False
)
#创建向量数据库
vector_store = Milvus(
    embedding_function=embeddings,
    collection_name="insurance_collection",
    builtin_function=BM25BuiltInFunction(analyzer_params={"type":"chinese"}),
    vector_field=["dense", "sparse"],
    connection_args={"uri":settings.rag.milvus_url},
    auto_id=True,
)

# 初始化pipeline

rag_pipeline = RagPipeline(vector_store)

# 创建 retriever
retriever = ParentChunkRetriever(vector_store)

#关闭资源
def close_rag():
    rag_pipeline.close()
    #关闭milvus
    vector_store.client.close()