"""知识库检索与问答评估引擎（M-17，PRD 25.2～25.6）。"""

import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.agent.runtime import execute_qa_run
from backend.core.config import apply_runtime_overrides, get_settings
from backend.evaluation.models import EvalCase, EvalRun
from backend.knowledge.chunking import DEFAULT_CHUNKER
from backend.knowledge.models import Chunk, Document, KnowledgeBase, Setting
from backend.knowledge.retrieval import HybridRetriever, RetrievalQuery


def seed_default_cases(db: Session, kb_id: int) -> list[EvalCase]:
    """为指定知识库初始化默认评估测试集（若已存在则直接返回）。"""
    kb = db.get(KnowledgeBase, kb_id)
    if kb is None:
        raise ValueError(f"knowledge base {kb_id} not found")

    existing = list(
        db.scalars(
            select(EvalCase)
            .where(EvalCase.knowledge_base_id == kb_id)
            .order_by(EvalCase.id)
        )
    )
    if existing:
        return existing

    cases: list[EvalCase] = []
    docs = list(
        db.scalars(
            select(Document)
            .where(Document.knowledge_base_id == kb_id)
            .order_by(Document.id)
            .limit(2)
        )
    )
    for idx, doc in enumerate(docs):
        first_chunk = db.execute(
            select(Chunk)
            .where(Chunk.document_id == doc.id)
            .order_by(Chunk.chunk_index)
            .limit(1)
        ).scalar_one_or_none()
        snippet_words = [
            w.strip("，。,.：:；;（）()")
            for w in (first_chunk.content.split() if first_chunk else [])
            if len(w.strip("，。,.：:；;（）()")) >= 2
        ]
        keywords = snippet_words[:2] if snippet_words else [doc.title]
        cases.append(
            EvalCase(
                knowledge_base_id=kb_id,
                case_code=f"KB-EVAL-00{idx + 4}",
                category="qa",
                query=f"请说明 {doc.title} 中 {' '.join(keywords)} 的作用和机制？",
                expected_keywords=keywords,
                expect_abstention=False,
            )
        )

    cases.append(
        EvalCase(
            knowledge_base_id=kb_id,
            case_code="KB-EVAL-013",
            category="abstention",
            query="请解释量子超导纠错码在火星基地供电网中的具体应用参数？",
            expected_keywords=[],
            expect_abstention=True,
        )
    )
    for c in cases:
        db.add(c)
    db.commit()
    for c in cases:
        db.refresh(c)
    return cases


def _matches_keywords(text: str, keywords: list[str]) -> bool:
    if not keywords:
        return True
    lower = text.lower()
    return any(kw.lower() in lower for kw in keywords)


def run_evaluation(
    db: Session,
    *,
    kb_id: int,
    strategy: str = "hybrid",
    top_k: int = 5,
) -> EvalRun:
    """执行一次可复现评估并持久化实验配置与指标。"""
    kb = db.get(KnowledgeBase, kb_id)
    if kb is None:
        raise ValueError(f"knowledge base {kb_id} not found")

    cases = seed_default_cases(db, kb_id)
    retriever = HybridRetriever(db)

    override_row = db.execute(
        select(Setting).where(Setting.key == "runtime_overrides")
    ).scalar_one_or_none()
    cfg = apply_runtime_overrides(
        get_settings(), override_row.value if override_row else None
    )
    model_name = cfg.llm_model if cfg.llm_provider == "openai" else "local-extractive"

    retrieval_total = 0
    hits_at_5 = 0
    rr_sum = 0.0
    total_citations = 0
    valid_citations = 0
    abstention_total = 0
    abstention_correct = 0
    passed_cases = 0
    latencies: list[float] = []
    details: list[dict] = []

    for case in cases:
        keywords = list(case.expected_keywords or [])
        t0 = time.perf_counter()
        ret_res = retriever.search(
            RetrievalQuery(
                query=case.query,
                knowledge_base_ids=[kb_id],
                method=strategy,
                top_k=top_k,
                rerank=True,
            )
        )
        lat_ms = round((time.perf_counter() - t0) * 1000, 2)
        latencies.append(lat_ms)

        qa_res = execute_qa_run(
            db,
            query=case.query,
            knowledge_base_ids=[kb_id],
            mode="qa",
            max_steps=2,
            retrieval_method=strategy,
        )
        answer = qa_res.run.final_answer or ""

        if case.expect_abstention:
            abstention_total += 1
            abstained = (
                ("不足" in answer or "没有检索到" in answer)
                and len(qa_res.citations) == 0
            )
            if abstained:
                abstention_correct += 1
            case_passed = abstained
            rank_hit = None
        else:
            retrieval_total += 1
            rank_hit = None
            for i, h in enumerate(ret_res.hits[:5]):
                if _matches_keywords(h.content, keywords):
                    rank_hit = i + 1
                    break
            if rank_hit is not None:
                hits_at_5 += 1
                rr_sum += 1.0 / rank_hit

            for cit in qa_res.citations:
                total_citations += 1
                if cit.chunk_id is not None:
                    valid_citations += 1

            ans_ok = _matches_keywords(answer, keywords)
            cit_ok = len(qa_res.citations) > 0 and all(
                c.chunk_id is not None for c in qa_res.citations
            )
            case_passed = (rank_hit is not None) and ans_ok and cit_ok

        if case_passed:
            passed_cases += 1

        details.append(
            {
                "case_code": case.case_code,
                "category": case.category,
                "passed": case_passed,
                "rank_hit": rank_hit,
                "citation_count": len(qa_res.citations),
                "latency_ms": lat_ms,
            }
        )

    run = EvalRun(
        knowledge_base_id=kb_id,
        strategy=strategy,
        model_name=model_name,
        chunk_strategy=DEFAULT_CHUNKER.name,
        total_cases=len(cases),
        passed_cases=passed_cases,
        hit_rate_at_5=round(hits_at_5 / retrieval_total, 4) if retrieval_total else 1.0,
        mrr=round(rr_sum / retrieval_total, 4) if retrieval_total else 1.0,
        citation_validity=(
            round(valid_citations / total_citations, 4) if total_citations else 1.0
        ),
        abstention_accuracy=(
            round(abstention_correct / abstention_total, 4)
            if abstention_total
            else 1.0
        ),
        avg_latency_ms=round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
        details=details,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run
