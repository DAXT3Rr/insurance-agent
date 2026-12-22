from typing import Any
from uuid import uuid4
import time

from langchain.chat_models import init_chat_model

from langchain_core.documents import Document
from langchain_core.messages import SystemMessage, HumanMessage
from langchain_milvus import Milvus
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter
from langchain_openai.chat_models.base import OpenAITimeoutError
from mineru import MinerU
from openai.types import vector_store

from app.core.config import settings, APP_ROOT
from app.infra.database import AsyncSessionFactory
from app.modules.product.models import Product
from app.rag.models import ParentChunk
from app.rag.repository import ParentChunkRepository


#agent优化mineru解析文档，可能标题有问题需要优化
MARKDOWN_OPTIMIZATION_PROMPT = """
下面这份Markdown文档是从保险条款PDF解析得来，由于PDF中各个小节是表格形式存在，所以解析时出现所乱。
分析内容，帮我转为格式化Markdown文本
- 标题等级要从1级标题开始，逐层增加，目录和文档名不计入标题等级
- 输出结果中不要包含正文开始之前的部分
- 输出结果只包含Markdown正文，不要解释或代码围栏
- 不要修改保险条款
""".strip()


class RagPipeline:
    #传入milvus库实例，因为一个milvus实例就行了，没必要在这里面再生成一个
    def __init__(self, vector_store: Milvus):
        #创建mineru的文档解析
        self._mineru = MinerU(
            #传入官网api进行精准解析（free）
            settings.rag.mineru_token
        )
        #langchain函数创建模型
        self._llm = init_chat_model(
            #模型名
            settings.llm.chat_model,
            #指定供应商
            model_provider="openai",
            #api
            api_key=settings.llm.api_key,
            # 显式传入 base_url，确保使用配置的接口地址
            base_url=settings.llm.base_url,
            #设置不思考
            extra_body={
                "thinking": {
                    "type":"disabled",
                }
            },
            # 优化：收缩输出token上限，格式优化不需要3万token，减少生成耗时
            max_tokens=10000,
            # 优化：大幅延长超时时间，覆盖长文生成场景
            timeout=180,
        )
        #langchain的markdown切分器（父块）返回langchain定义的document类列表
        self._markdown_splitter = MarkdownHeaderTextSplitter(
            headers_to_split_on=[
                #最多切四级标题
                ('#', 'h1'),
                ('##', 'h2'),
                ('###', 'h3'),
                ('####', 'h4'),
            ],
            #不带标题
            #document类里的metadata里有标题
            strip_headers=True,
        )
        #langchain的根据字数的切分器（子块）
        self._child_splitter = RecursiveCharacterTextSplitter(
            #块大小
            chunk_size=500,
            #重叠为块大小的10%（防止块之间有句子截断，所以加一点上一块最后的文段）
            chunk_overlap=50,
            #再超出字数限制的时候，按照下面规则（先按\n\n、再按\n....）截断保证语义
            separators=["\n\n", "\n", "。", "；", ";", "，", ","],
            #end结束切分
            keep_separator="end",
        )
        #milvus库实例
        self._vector_store = vector_store

    #主程序：文档解析、文档优化、父子切分和存库
    #根据产品进行rag所以需要产品id
    async def ingest(
            self,
            product: Product
    ):
        # 加载解析文档
        #用setting里的根目录路径app_root
        file_path = APP_ROOT / 'data' /'raw'/ 'kb' / product.clause_name
        markdown = self._parse_document(str(file_path))
        # 切分文档
        parent_chunks, child_chunks = self._split_documents(markdown, product)
        # 存入向量库（milvus向量库会自动把document里的metadata转为表的普通字段）
        self._save_child_chunks(child_chunks, product)
        # 存入数据库
        await self._save_parent_chunks(parent_chunks=parent_chunks, product=product)

    #批量保存父块
    async def _save_parent_chunks(
            self,
            #定义的orm对象
            parent_chunks: list[ParentChunk],
            product: Product
    ):
        #这里可以依赖注入，只不过没有注入
        async with AsyncSessionFactory() as session:
            async with session.begin():
                #父块存入数据库
                repo = ParentChunkRepository(session)
                #先删除里面重复产品的（适配修改）
                await repo.delete_by_product(product.id)
                #再存入数据库
                repo.add_all(parent_chunks)

    # 分批入库，解决 embedding 批量超限问题
    #批量保存子块（milvus会将document里metadata自动转化为普通字段）
    def _save_child_chunks(self, child_chunks: list[Document], product: Product):
        # 先删除重复产品的向量数据（仅执行一次，避免循环中重复删除）
        self._vector_store.delete(expr=f"product_id == {product.id}")

        # 单批最大文本数，接口硬上限20，设16预留安全余量
        batch_size = 16
        # 分批向量化并存入Milvus
        for i in range(0, len(child_chunks), batch_size):
            batch = child_chunks[i:i + batch_size]
            self._vector_store.add_documents(batch)

    # 优化：增加超时自动重试机制（指数退避）
    #mineru解析文档
    def _parse_document(
            self,
            file_path
    ):
        result = self._mineru.extract(str(file_path))
        max_retries = 3
        retry_delay = 2
        
        for attempt in range(max_retries):
            try:
                #大模型修正标题
                response = self._llm.invoke([
                    SystemMessage(MARKDOWN_OPTIMIZATION_PROMPT),
                    HumanMessage(result.markdown)
                ])
                return response.content
            except OpenAITimeoutError:
                if attempt == max_retries - 1:
                    # 最后一次重试失败，抛出异常
                    raise
                # 等待后重试，每次等待时间翻倍
                time.sleep(retry_delay)
                retry_delay *= 2

    #对解析好的文档（markdown）进行父子块切分
    def _split_documents(
            self,
            markdown: str | list[str | dict[Any, Any]],
            product: Product
    ):
        #进行markdown切分（父）
        sections = self._markdown_splitter.split_text(markdown)
        # 处理父子块
        parent_chunks: list[ParentChunk] = []
        child_chunks: list[Document] = []
        #循环markdown切分器切好的document列表里的每一个document类
        for section in sections:
            #document里的metadata里有章节路径
            section_path = list(section.metadata.values())
            #model定义的存入数据库的类（orm）
            parent = ParentChunk(
                #id由uuid自动生成
                id=uuid4(),
                #由参数里的产品给
                product_id=product.id,
                #具体文段
                content=section.page_content,
                #章节路径
                section_path=section_path,
                #产品名称
                clause_name=product.clause_name
            )
            parent_chunks.append(parent)
            #这里切出来为父块的document，子块里需要对应父块的id所以在metadata加上产品和父块id
            section.metadata = {
                "product_id": product.id,
                "parent_id": str(parent.id),
            }
            #用字数切分器再对父块进行子块切分
            children = self._child_splitter.split_documents([section])
            #在切好的子块文段前再加上标题，无标题检索性能会下降
            section_path_header = "\n".join(section_path) + "\n"
            for c in children:
                c.page_content = section_path_header + c.page_content

            child_chunks.extend(children)

        return parent_chunks, child_chunks

    #关闭mineru解析和milvus向量库实例
    def close(self):
        self._mineru.close()
        self._vector_store.client.close()
