"""学习辅助核心服务（M-12 / Spec 0020）：LLM 个性化学习路线、AI 主观题判卷与 FSRS v4.5 间隔重复调度。"""

import json
import math
import re
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.llm import OpenAICompatibleLLMClient, get_llm_client
from backend.knowledge.embedding import (
    is_kb_local_only,
    is_loopback_url,
    resolve_runtime_settings,
)
from backend.knowledge.models import Chunk, KnowledgeBase, Setting, utcnow
from backend.knowledge.retrieval import HybridRetriever, RetrievalQuery
from backend.learning.models import LearningItem, LearningPlan, ReviewCard

FSRS_STATE_KEY = "card_fsrs_state"
_WORD_RE = re.compile(r"[A-Za-z0-9_]{2,}|[\u4e00-\u9fff]")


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
            rerank=True,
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

    cfg = resolve_runtime_settings(db)
    client = get_llm_client(cfg)
    can_use_llm = isinstance(client, OpenAICompatibleLLMClient) and (
        not is_kb_local_only(kb) or is_loopback_url(cfg.llm_base_url)
    )
    level_hint = {
        "beginner": "面向零基础初学者，侧重核心概念通俗解释与基础识记题",
        "intermediate": "面向进阶学习者，侧重原理解析、应用场景与对比理解题",
        "advanced": "面向高阶专家，侧重架构权衡、边界条件与深度案例分析题",
    }.get(level, "面向进阶学习者")

    enriched_cards: list[tuple[str, str, str, str, int]] = []
    if can_use_llm and source_pairs:
        try:
            raw_material = "\n\n".join(
                f"[片段{i + 1} id={cid}] 标题：{t}\n内容：{s}"
                for i, (t, s, cid) in enumerate(source_pairs)
            )
            llm_res = client.chat(
                [
                    {
                        "role": "system",
                        "content": (
                            f"你是科学学习教练（{level_hint}）。请基于给定知识片段生成结构化学习单元。"
                            "严格输出 JSON 数组，每项包含："
                            '{"title":"知识点标题","summary":"精炼讲解","question":"主动回忆测试题","answer":"标准参考答案","index":1}'
                        ),
                    },
                    {"role": "user", "content": f"学习目标：{goal}\n\n资料：\n{raw_material}"},
                ],
                temperature=0.2,
                max_tokens=1500,
            )
            m = re.search(r"\[.*\]", llm_res.content, re.DOTALL)
            if m:
                arr = json.loads(m.group(0))
                if isinstance(arr, list):
                    for pos, entry in enumerate(arr[: len(source_pairs)]):
                        if not isinstance(entry, dict):
                            continue
                        src_idx = max(0, min(int(entry.get("index", pos + 1)) - 1, len(source_pairs) - 1))
                        orig_t, orig_s, cid = source_pairs[src_idx]
                        enriched_cards.append(
                            (
                                str(entry.get("title") or orig_t)[:300],
                                str(entry.get("summary") or orig_s),
                                str(entry.get("question") or f"请阐述「{orig_t}」的核心原理："),
                                str(entry.get("answer") or orig_s),
                                cid,
                            )
                        )
        except Exception:  # noqa: BLE001
            enriched_cards = []

    if not enriched_cards:
        q_prefix = {
            "beginner": "【入门概念】请用自己的话简述",
            "intermediate": "【原理应用】请阐述",
            "advanced": "【深度权衡】请深入剖析",
        }.get(level, "请简述")
        enriched_cards = [
            (
                title,
                summary,
                f"{q_prefix}「{title[:120]}」的核心要点、机制与适用场景：",
                summary,
                chunk_id,
            )
            for title, summary, chunk_id in source_pairs
        ]

    plan = LearningPlan(
        knowledge_base_id=knowledge_base_id,
        goal=goal.strip(),
        level=level,
        status="active",
    )
    db.add(plan)
    db.flush()

    for title, summary, question, answer, chunk_id in enriched_cards:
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
                question=question,
                answer=answer,
                source_chunk_id=chunk_id,
            )
        )

    db.commit()
    db.refresh(plan)
    return plan


def _read_fsrs_map(db: Session) -> dict[str, dict]:
    row = db.scalar(select(Setting).where(Setting.key == FSRS_STATE_KEY))
    if row is None or not isinstance(row.value, dict):
        return {}
    return {str(k): dict(v) for k, v in row.value.items() if isinstance(v, dict)}


def _write_fsrs_map(db: Session, data: dict[str, dict]) -> None:
    row = db.scalar(select(Setting).where(Setting.key == FSRS_STATE_KEY))
    if row is None:
        db.add(Setting(key=FSRS_STATE_KEY, value=data))
    else:
        row.value = data


def get_card_fsrs_state(db: Session, card_id: int) -> dict:
    fmap = _read_fsrs_map(db)
    return fmap.get(
        str(card_id),
        {"stability": 0.0, "difficulty": 5.0, "lapses": 0, "interval_days": 0},
    )


def submit_card_review(
    db: Session,
    card_id: int,
    *,
    correct: bool = True,
    rating: str | None = None,
) -> ReviewCard:
    """使用 FSRS v4.5 记忆衰减曲线调度下次复习时间与掌握度（兼容布尔 correct 与 4 档 rating，Spec 0020）。"""
    card = db.get(ReviewCard, card_id)
    if card is None:
        raise ValueError(f"review card {card_id} not found")

    # 评分映射：1=again(遗忘), 2=hard(吃力), 3=good(掌握), 4=easy(轻松)
    grade_map = {"again": 1, "hard": 2, "good": 3, "easy": 4}
    grade = grade_map.get((rating or "").lower(), 3 if correct else 1)
    is_pass = grade >= 2

    now = utcnow()
    prev_reviewed = card.last_reviewed_at
    elapsed_days = (
        max(0.0, (now - prev_reviewed.replace(tzinfo=now.tzinfo)).total_seconds() / 86400.0)
        if prev_reviewed is not None
        else 0.0
    )

    fmap = _read_fsrs_map(db)
    st = fmap.get(str(card.id), {"stability": 0.0, "difficulty": 5.0, "lapses": 0})
    s = float(st.get("stability") or 0.0)
    d = float(st.get("difficulty") or 5.0)
    lapses = int(st.get("lapses") or 0)

    # 更新难度 D in [1.0, 10.0]
    d = min(10.0, max(1.0, d - 0.65 * (grade - 3)))

    if s <= 0.0:
        # 首次复习初始稳定性 S0(G)
        init_s = {1: 0.4, 2: 1.2, 3: 3.0, 4: 7.0}[grade]
        s = init_s
    else:
        # 可提取率 R = (1 + t / (9 * S))^-1
        r = math.pow(1.0 + elapsed_days / max(0.5, 9.0 * s), -1.0)
        if grade == 1:
            lapses += 1
            s = max(0.5, s * 0.28)
        else:
            hard_penalty = 0.75 if grade == 2 else 1.0
            easy_bonus = 1.35 if grade == 4 else 1.0
            growth = 1.0 + math.exp(0.95) * (11.0 - d) * math.pow(s, -0.18) * (math.exp(0.7 * (1.0 - r)) - 1.0 + 0.45)
            s = min(3650.0, s * (1.0 + (growth - 1.0) * hard_penalty * easy_bonus))

    card.review_count += 1
    card.last_reviewed_at = now
    if grade == 1:
        interval_days = 0
        card.next_review_at = now
    else:
        card.correct_count += 1
        interval_days = max(1, round(s * 0.9))
        card.next_review_at = now + timedelta(days=interval_days)

    fmap[str(card.id)] = {
        "stability": round(s, 2),
        "difficulty": round(d, 2),
        "lapses": lapses,
        "interval_days": interval_days,
        "last_grade": grade,
    }
    _write_fsrs_map(db, fmap)

    if card.learning_item_id is not None:
        item = db.get(LearningItem, card.learning_item_id)
        if item is not None:
            delta_map = {1: -25, 2: 20, 3: 40, 4: 55}
            item.mastery_score = min(100, max(0, item.mastery_score + delta_map[grade]))
            item.status = "mastered" if item.mastery_score >= 80 else "learning"

    db.commit()
    db.refresh(card)
    return card


def evaluate_free_answer(db: Session, card_id: int, user_answer: str) -> dict:
    """对用户填写的主观题回答执行 AI 判卷与知识点查漏补缺（离线亦有词项覆盖评分，Spec 0020）。"""
    card = db.get(ReviewCard, card_id)
    if card is None:
        raise ValueError(f"review card {card_id} not found")
    ans = user_answer.strip()
    if not ans:
        return {
            "card_id": card.id,
            "score": 0,
            "verdict": "incorrect",
            "feedback": "尚未输入作答内容，请先尝试用自己的话回忆核心要点。",
            "suggested_rating": "again",
        }

    kb = db.get(KnowledgeBase, card.knowledge_base_id)
    cfg = resolve_runtime_settings(db)
    client = get_llm_client(cfg)
    can_use_llm = isinstance(client, OpenAICompatibleLLMClient) and (
        not is_kb_local_only(kb) or is_loopback_url(cfg.llm_base_url)
    )
    if can_use_llm:
        try:
            res = client.chat(
                [
                    {
                        "role": "system",
                        "content": (
                            "你是严谨友善的知识复习判卷老师。对比『参考答案』评价『用户作答』。"
                            '严格输出 JSON：{"score":0到100整数,"verdict":"correct|partial|incorrect",'
                            '"feedback":"指出答对的亮点与遗漏的关键点（80字内）","suggested_rating":"easy|good|hard|again"}'
                        ),
                    },
                    {
                        "role": "user",
                        "content": f"问题：{card.question}\n参考答案：{card.answer}\n用户作答：{ans}",
                    },
                ],
                temperature=0.1,
                max_tokens=300,
            )
            m = re.search(r"\{.*\}", res.content, re.DOTALL)
            if m:
                obj = json.loads(m.group(0))
                score = max(0, min(100, int(obj.get("score", 60))))
                rating = str(obj.get("suggested_rating") or "good").lower()
                if rating not in {"again", "hard", "good", "easy"}:
                    rating = "good" if score >= 70 else ("hard" if score >= 45 else "again")
                return {
                    "card_id": card.id,
                    "score": score,
                    "verdict": str(obj.get("verdict") or ("correct" if score >= 75 else "partial")),
                    "feedback": str(obj.get("feedback") or "已完成判卷。"),
                    "suggested_rating": rating,
                }
        except Exception:  # noqa: BLE001
            pass

    ref_tokens = {t.lower() for t in _WORD_RE.findall(card.answer)}
    usr_tokens = {t.lower() for t in _WORD_RE.findall(ans)}
    cov = len(ref_tokens & usr_tokens) / max(1, len(ref_tokens))
    score = min(100, round(cov * 125))
    if score >= 80:
        verdict, rating, fb = "correct", "easy", "核心概念覆盖完整，表述准确！"
    elif score >= 55:
        verdict, rating, fb = "partial", "good", "已命中主要知识点，建议对照参考答案补充细节。"
    elif score >= 30:
        verdict, rating, fb = "partial", "hard", "仅覆盖部分关键词，存在关键要点遗漏，建议缩短复习间隔。"
    else:
        verdict, rating, fb = "incorrect", "again", "与参考答案核心要点偏差较大，建议重新阅读对应知识片段。"
    return {
        "card_id": card.id,
        "score": score,
        "verdict": verdict,
        "feedback": fb,
        "suggested_rating": rating,
    }
