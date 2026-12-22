import asyncio

from langchain_milvus import Milvus, BM25BuiltInFunction
from langchain_openai import OpenAIEmbeddings

from app.core.config import settings
from app.core.logging import get_logger
from app.infra.database import AsyncSessionFactory, close_database
from app.modules.product.service import ProductService
from app.rag.batch_pipeline import RagPipeline
from openai import OpenAI

from mineru import MinerU

import httpx
from app.rag.retriever import ParentChunkRetriever
from app.core.config import settings, APP_ROOT
async def main() -> None:
    embeddings = OpenAIEmbeddings(
        model=settings.rag.embedding_model,
        base_url=settings.rag.embedding_base_url,
        api_key=settings.rag.embedding_api_key,
        check_embedding_ctx_length=False
    )
    vector_store = Milvus(
        embedding_function=embeddings,
        collection_name="insurance_collection",
        builtin_function=BM25BuiltInFunction(analyzer_params={"type":"chinese"}),
        vector_field=["dense", "sparse"],
        connection_args={"uri":settings.rag.milvus_url},
        auto_id=True,
    )
    retriever = ParentChunkRetriever(vector_store)

    parent_chunks = await retriever.retrieve(
    query="保险合同的等待期是多久？",
    k=5,
    product_id=1,
    )

    for parent_chunk in parent_chunks:
        print("="*80)
        print("product_id =", parent_chunk.product_id)
        print("clause_name =", parent_chunk.clause_name)
        print("section_path =", parent_chunk.section_path)
        print("content =", parent_chunk.content)

if __name__ == "__main__":
    asyncio.run(main())