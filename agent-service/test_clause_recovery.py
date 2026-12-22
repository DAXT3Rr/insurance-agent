from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, call, patch

from app.agents import clause_recovery
from app.agents.clause_recovery import (
    EvidenceDecision,
    EVIDENCE_CHECK_UNAVAILABLE,
    INSUFFICIENT_EVIDENCE,
    SEARCH_UNAVAILABLE,
    retrieve_clause_with_recovery,
)


def passage(chunk_id, title):
    return SimpleNamespace(id=chunk_id, section_path=[title], content=title)


class ClauseRecoveryTests(IsolatedAsyncioTestCase):
    async def test_sufficient_first_search_does_not_expand(self):
        relevant = passage("A", "犹豫期")
        unrelated = passage("B", "保险期间")
        retrieve = AsyncMock(return_value=[unrelated, relevant])
        with patch.object(
            clause_recovery, "_check_evidence",
            new=AsyncMock(return_value=EvidenceDecision(sufficient=True, supporting_passages=[2])),
        ) as check:
            result = await retrieve_clause_with_recovery(retrieve, "冷静期多久？", 5, 1, "商品 A")

        self.assertEqual(result, [relevant])
        retrieve.assert_awaited_once_with("冷静期多久？", 5, 1)
        check.assert_awaited_once_with("冷静期多久？", "商品 A", [unrelated, relevant], allow_expansion=True)

    async def test_empty_first_search_retries_at_most_three_distinct_queries_with_same_id(self):
        relevant = passage("A", "犹豫期")
        retrieve = AsyncMock(side_effect=[[], [relevant], [], []])
        with patch.object(
            clause_recovery, "_check_evidence",
            new=AsyncMock(side_effect=[
                EvidenceDecision(sufficient=False, alternative_queries=[
                    "", "first query", "犹豫期", "犹豫期 ", "解除合同期限", "签收后解除合同", "多余查询",
                ]),
                EvidenceDecision(sufficient=True, supporting_passages=[1], alternative_queries=["不能再搜"]),
            ]),
        ) as check:
            result = await retrieve_clause_with_recovery(retrieve, "First  Query", 5, 1, "商品 A")

        self.assertEqual(result, [relevant])
        self.assertEqual(retrieve.await_args_list, [
            call("First  Query", 5, 1),
            call("犹豫期", 5, 1),
            call("解除合同期限", 5, 1),
            call("签收后解除合同", 5, 1),
        ])
        self.assertEqual(check.await_args_list[-1].kwargs, {"allow_expansion": False})

    async def test_insufficient_evidence_merges_and_deduplicates_parent_chunks(self):
        unrelated = passage("B", "一般退保流程")
        relevant = passage("A", "犹豫期")
        retrieve = AsyncMock(side_effect=[[unrelated], [unrelated, relevant], [relevant]])
        with patch.object(
            clause_recovery, "_check_evidence",
            new=AsyncMock(side_effect=[
                EvidenceDecision(sufficient=False, alternative_queries=["犹豫期", "签收后的解除期限"]),
                EvidenceDecision(sufficient=True, supporting_passages=[2]),
            ]),
        ) as check:
            result = await retrieve_clause_with_recovery(retrieve, "刚收到保单能反悔多久？", 5, 1, "商品 A")

        self.assertEqual(result, [relevant])
        check.assert_has_awaits([
            call("刚收到保单能反悔多久？", "商品 A", [unrelated], allow_expansion=True),
            call("刚收到保单能反悔多久？", "商品 A", [unrelated, relevant], allow_expansion=False),
        ])

    async def test_empty_retry_returns_insufficient_evidence(self):
        retrieve = AsyncMock(side_effect=[[], [], []])
        with patch.object(
            clause_recovery, "_check_evidence",
            new=AsyncMock(return_value=EvidenceDecision(sufficient=False, alternative_queries=["术语一", "术语二"])),
        ) as check:
            result = await retrieve_clause_with_recovery(retrieve, "条款问题", 5, 1, "商品 A")
        self.assertEqual(result, INSUFFICIENT_EVIDENCE)
        self.assertEqual(retrieve.await_count, 3)
        self.assertEqual(check.await_count, 1)

    async def test_insufficient_retry_does_not_trigger_another_round(self):
        retrieve = AsyncMock(side_effect=[[], [passage("B", "申请材料")]])
        with patch.object(
            clause_recovery, "_check_evidence",
            new=AsyncMock(side_effect=[
                EvidenceDecision(sufficient=False, alternative_queries=["签收期限"]),
                EvidenceDecision(sufficient=False, alternative_queries=["不要再搜"]),
            ]),
        ):
            result = await retrieve_clause_with_recovery(retrieve, "反悔多久", 5, 1, "商品 A")
        self.assertEqual(result, INSUFFICIENT_EVIDENCE)
        self.assertEqual(retrieve.await_count, 2)

    async def test_initial_connection_failure_does_not_trigger_query_expansion(self):
        retrieve = AsyncMock(side_effect=TimeoutError)
        with patch.object(clause_recovery, "_check_evidence", new=AsyncMock()) as check:
            result = await retrieve_clause_with_recovery(retrieve, "等待期", 5, 1, "商品 A")
        self.assertEqual(result, SEARCH_UNAVAILABLE)
        self.assertEqual(retrieve.await_count, 1)
        check.assert_not_awaited()

    async def test_failed_alternative_does_not_drop_evidence_from_other_query(self):
        relevant = passage("A", "犹豫期")
        retrieve = AsyncMock(side_effect=[[], TimeoutError(), [relevant]])
        with patch.object(
            clause_recovery, "_check_evidence",
            new=AsyncMock(side_effect=[
                EvidenceDecision(sufficient=False, alternative_queries=["犹豫期", "签收后的解除期限"]),
                EvidenceDecision(sufficient=True, supporting_passages=[1]),
            ]),
        ):
            result = await retrieve_clause_with_recovery(retrieve, "反悔多久", 5, 1, "商品 A")
        self.assertEqual(result, [relevant])

    async def test_all_failed_alternatives_report_service_failure(self):
        retrieve = AsyncMock(side_effect=[[], TimeoutError(), TimeoutError()])
        with patch.object(
            clause_recovery, "_check_evidence",
            new=AsyncMock(return_value=EvidenceDecision(sufficient=False, alternative_queries=["犹豫期", "签收期限"])),
        ) as check:
            result = await retrieve_clause_with_recovery(retrieve, "反悔多久", 5, 1, "商品 A")
        self.assertEqual(result, SEARCH_UNAVAILABLE)
        self.assertEqual(check.await_count, 1)

    async def test_model_failure_does_not_report_a_corpus_miss(self):
        retrieve = AsyncMock(return_value=[])
        with patch.object(clause_recovery, "_check_evidence", new=AsyncMock(side_effect=TimeoutError)):
            result = await retrieve_clause_with_recovery(retrieve, "反悔多久", 5, 1, "商品 A")
        self.assertEqual(result, EVIDENCE_CHECK_UNAVAILABLE)
        self.assertEqual(retrieve.await_count, 1)
