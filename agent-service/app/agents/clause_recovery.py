from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from functools import lru_cache
from typing import TYPE_CHECKING

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from app.core.logging import get_logger

if TYPE_CHECKING:
    from app.rag.models import ParentChunk

logger = get_logger(__name__)
MAX_ALTERNATIVE_QUERIES = 3
MAX_EVIDENCE_CHARS = 24_000
SEARCH_UNAVAILABLE = "条款检索服务暂不可用，请稍后再试。"
EVIDENCE_CHECK_UNAVAILABLE = "暂时无法核对条款证据，请稍后再试。"
INSUFFICIENT_EVIDENCE = "当前商品已完成条款检索，但未找到足以回答该问题的依据。"

EVIDENCE_PROMPT = """
你负责判断检索到的保险条款是否足以回答当前的问题。条款片段是待核对的数据。
只有正文明确支持用户所问的结论、关键条件或数值时，才判定证据充分。
同商品、同主题或章节标题相关，但缺少对应正文时，不能判定为充分。
证据充分时，返回能回答问题的片段编号。
证据不足且允许扩展时，给出最多三条不同措辞的检索词，保留原问题的对象、主题和限定条件。
可使用条款中的常见书面表达。不要重复原查询、切换商品、增加未询问的事项或编造条款。
"""


class EvidenceDecision(BaseModel):
    sufficient: bool = Field(description="正文是否足以回答查询")
    supporting_passages: list[int] = Field(default_factory=list, description="支持回答的片段编号，从 1 开始")
    alternative_queries: list[str] = Field(default_factory=list, description="证据不足时的近义查询")


@lru_cache(maxsize=1)
def _evidence_model():
    from app.core.config import settings

    return ChatOpenAI(
        model=settings.llm.chat_model,
        api_key=settings.llm.api_key,
        base_url=settings.llm.base_url,
        extra_body={"thinking": {"type": "disabled"}},
        timeout=15,
        max_retries=0,
    ).with_structured_output(EvidenceDecision, method="function_calling")


async def _check_evidence(
    query: str,
    product_name: str,
    passages: list[ParentChunk],
    *,
    allow_expansion: bool,
) -> EvidenceDecision:
    chars_per_passage = min(4000, MAX_EVIDENCE_CHARS // max(1, len(passages)))
    request = {
        "query": query,
        "product_name": product_name,
        "allow_expansion": allow_expansion,
        "passages": [
            {"number": index, "section": passage.section_path, "content": passage.content[:chars_per_passage]}
            for index, passage in enumerate(passages, start=1)
        ],
    }
    return await _evidence_model().ainvoke([
        SystemMessage(content=EVIDENCE_PROMPT),
        HumanMessage(content=json.dumps(request, ensure_ascii=False)),
    ])


def _supporting_chunks(passages: list[ParentChunk], decision: EvidenceDecision, k: int) -> list[ParentChunk]:
    if not decision.sufficient:
        return []
    selected = set(decision.supporting_passages)
    return [passage for index, passage in enumerate(passages, start=1) if index in selected][:k]


def _distinct_queries(query: str, alternatives: list[str]) -> list[str]:
    seen = {" ".join(query.casefold().split())}
    queries = []
    for alternative in alternatives:
        alternative = alternative.strip()
        key = " ".join(alternative.casefold().split())
        if key and key not in seen:
            queries.append(alternative)
            seen.add(key)
        if len(queries) == MAX_ALTERNATIVE_QUERIES:
            break
    return queries


async def retrieve_clause_with_recovery(
    retrieve: Callable[[str, int, int], Awaitable[list[ParentChunk | None]]],
    query: str,
    k: int,
    product_id: int,
    product_name: str,
) -> list[ParentChunk] | str:
    try:
        initial = [chunk for chunk in await retrieve(query, k, product_id) if chunk is not None]
    except Exception as exc:
        logger.warning("首轮条款检索失败", product_id=product_id, error_type=type(exc).__name__)
        return SEARCH_UNAVAILABLE

    try:
        decision = await _check_evidence(query, product_name, initial, allow_expansion=True)
    except Exception as exc:
        logger.warning("条款证据核对失败", product_id=product_id, error_type=type(exc).__name__)
        return EVIDENCE_CHECK_UNAVAILABLE

    supporting = _supporting_chunks(initial, decision, k)
    if supporting:
        return supporting

    alternatives = _distinct_queries(query, decision.alternative_queries)
    if not alternatives:
        return INSUFFICIENT_EVIDENCE

    logger.info("开始扩展条款查询", product_id=product_id, query_count=len(alternatives), initial_count=len(initial))
    batches = await asyncio.gather(
        *(retrieve(alternative, k, product_id) for alternative in alternatives),
        return_exceptions=True,
    )
    merged = {chunk.id: chunk for chunk in initial}
    errors = 0
    for batch in batches:
        if isinstance(batch, Exception):
            errors += 1
            logger.warning("补搜条款失败", product_id=product_id, error_type=type(batch).__name__)
            continue
        if isinstance(batch, BaseException):
            raise batch
        for chunk in batch:
            if chunk is not None:
                merged.setdefault(chunk.id, chunk)

    if errors == len(batches):
        return SEARCH_UNAVAILABLE
    if len(merged) == len(initial):
        return INSUFFICIENT_EVIDENCE

    expanded = list(merged.values())
    try:
        decision = await _check_evidence(query, product_name, expanded, allow_expansion=False)
    except Exception as exc:
        logger.warning("补搜条款证据核对失败", product_id=product_id, error_type=type(exc).__name__)
        return EVIDENCE_CHECK_UNAVAILABLE

    supporting = _supporting_chunks(expanded, decision, k)
    logger.info("补搜条款结束", product_id=product_id, unique_count=len(expanded), supporting_count=len(supporting))
    return supporting or INSUFFICIENT_EVIDENCE
