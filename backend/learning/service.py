"""学习辅助核心服务（M-12）：学习计划生成、知识点提取与间隔重复复习。"""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.knowledge.models import Chunk, KnowledgeBase, utcnow
from backend.knowledge.retrieval import HybridRetriever, RetrievalQuery
from backend.learning.models import LearningItem, LearningPlan, ReviewCard


def generate_learning_plan(
    db: Session,
    *,
    knowledge_base_id: int,
    goal: str,
    level: str = "intermediate",
) -> LearningPlan:
    """基于知识库真实片段生成学习计划与复习卡片。"""
    kb = db.get(KnowledgeBase, knowledge_base_id)
    if kb is None:
        raise ValueError(f"knowledge base {knowledge_base_id} not found")

    res = HybridRetriever(db).search(
        RetrievalQuery(
            query=goal,
            knowledge_base_ids=[knowledge_base_id],
            method="hybrid",
            top_k=6,
            rerank=False,
        )
    )
    hits = res.hits
    if not hits:
        # 若检索无直接命中，回退读取知识库前 4 个片段作为入门学习资料
        fallback_chunks = list(
            db.scalars(
                select(Chunk)
                .where(Chunk.knowledge_base_id == knowledge_base_id)
                .order_by(Chunk.id)
                .limit(4)
            )
        )
        source_pairs = [
            (
                (c.title_path[-1] if c.title_path else f"知识点 #{i + 1}"),
                c.content[:240],
                c.id,
            )
            for i, c in enumerate(fallback_chunks)
        ]
    else:
        source_pairs = [
            (
                (h.title_path[-1] if h.title_path else f"知识点 #{i + 1}"),
                h.content[:240],
                h.chunk_id,
            )
            for i, h in enumerate(hits[:5])
        ]

    plan = LearningPlan(
        knowledge_base_id=knowledge_base_id,
        goal=goal.strip(),
        level=level,
        status="active",
    )
    db.add(plan)
    db.flush()

    for title, summary, chunk_id in source_pairs:
        item = LearningItem(
            plan_id=plan.id,
            title=title[:300],
            summary=summary,
            source_chunk_id=chunk_id,
            status="pending",
            mastery_score=0,
        )
        db.add(item)
        db.flush()

        db.add(
            ReviewCard(
                knowledge_base_id=knowledge_base_id,
                plan_id=plan.id,
                learning_item_id=item.id,
                question=f"请简述「{title[:120]}」的核心要点与作用：",
                answer=summary,
                source_chunk_id=chunk_id,
            )
        )

    db.commit()
    db.refresh(plan)
    return plan


def submit_card_review(db: Session, card_id: int, *, correct: bool) -> ReviewCard:
    """记录一次复习/测试结果，并按间隔重复规则更新下次复习时间与掌握度。"""
    card = db.get(ReviewCard, card_id)
    if card is None:
        raise ValueError(f"review card {card_id} not found")

    now = utcnow()
    card.review_count += 1
    card.last_reviewed_at = now
    if correct:
        card.correct_count += 1
        days = 1 if card.correct_count == 1 else (3 if card.correct_count == 2 else 7)
        card.next_review_at = now + timedelta(days=days)
    else:
        card.next_review_at = now

    if card.learning_item_id is not None:
        item = db.get(LearningItem, card.learning_item_id)
        if item is not None:
            if correct:
                item.mastery_score = min(100, item.mastery_score + 40)
                item.status = "mastered" if item.mastery_score >= 80 else "learning"
            else:
                item.mastery_score = max(0, item.mastery_score - 20)
                item.status = "learning"

    db.commit()
    db.refresh(card)
    return card
