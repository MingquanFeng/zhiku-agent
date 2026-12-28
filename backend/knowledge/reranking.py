"""重排序统一接口与降级策略（M-06，PRD 第 10 章 / 29.1 Reranker）。"""

import logging
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass

logger = logging.getLogger(__name__)

_WORD_OR_CJK_RE = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]")
_PUNCT_RE = re.compile(r"[\s？?！!。.,，、：:；;\"'()（）]+")
_ZH_STOP_CHARS = frozenset("的了吗呢吧啊呀哦是有在和与或及跟把被让给向从到对为以哪什么怎谁几多")


def _extract_terms(text: str, *, drop_stopwords: bool = False) -> list[str]:
    terms = [t.lower() for t in _WORD_OR_CJK_RE.findall(text)]
    if drop_stopwords:
        filtered = [t for t in terms if t not in _ZH_STOP_CHARS]
        if filtered:
            return filtered
    return terms


@dataclass
class RerankCandidate:
    chunk_id: int
    content: str
    title_path: list[str] | None = None
    retrieval_score: float = 0.0


@dataclass
class RerankScore:
    chunk_id: int
    score: float


@dataclass
class RerankOutcome:
    ordered_ids: list[int]
    scores: dict[int, float]
    reranked: bool
    degraded: bool
    degrade_reason: str | None = None
    reranker_name: str | None = None


class Reranker(ABC):
    """重排序器统一接口（PRD 29.1）。"""

    name: str = "reranker"

    @abstractmethod
    def rerank(
        self, query: str, candidates: list[RerankCandidate], top_k: int
    ) -> list[RerankScore]:
        """对候选片段重新评分并按相关性从高到低返回。"""


class LexicalOverlapReranker(Reranker):
    """本地零依赖重排序器：基于词项覆盖率、连续短语命中与标题匹配重排。"""

    name = "lexical-overlap"

    def rerank(
        self, query: str, candidates: list[RerankCandidate], top_k: int
    ) -> list[RerankScore]:
        q_terms = _extract_terms(query, drop_stopwords=True)
        q_unique = set(q_terms)
        q_bigrams = {
            (q_terms[i], q_terms[i + 1]) for i in range(max(0, len(q_terms) - 1))
        }
        q_norm = _PUNCT_RE.sub("", query).lower()

        scored: list[RerankScore] = []
        for cand in candidates:
            if not q_unique:
                scored.append(
                    RerankScore(chunk_id=cand.chunk_id, score=cand.retrieval_score)
                )
                continue

            c_terms = _extract_terms(cand.content)
            t_terms = _extract_terms(" ".join(cand.title_path or []))
            c_set = set(c_terms)
            t_set = set(t_terms)

            combined_cov = len(q_unique & (c_set | t_set)) / len(q_unique)
            content_cov = len(q_unique & c_set) / len(q_unique)
            title_cov = len(q_unique & t_set) / len(q_unique)

            bigram_cov = 0.0
            if q_bigrams:
                c_bigrams = {
                    (c_terms[i], c_terms[i + 1])
                    for i in range(max(0, len(c_terms) - 1))
                } | {
                    (t_terms[i], t_terms[i + 1])
                    for i in range(max(0, len(t_terms) - 1))
                }
                bigram_cov = len(q_bigrams & c_bigrams) / len(q_bigrams)

            c_norm = _PUNCT_RE.sub("", cand.content).lower()
            exact_bonus = 0.25 if q_norm and q_norm in c_norm else 0.0
            score = (
                0.40 * combined_cov
                + 0.20 * content_cov
                + 0.20 * bigram_cov
                + 0.10 * title_cov
                + 0.10 * min(1.0, max(0.0, cand.retrieval_score))
                + exact_bonus
            )
            scored.append(RerankScore(chunk_id=cand.chunk_id, score=round(score, 6)))

        scored.sort(key=lambda s: s.score, reverse=True)
        return scored[:top_k]


DEFAULT_RERANKER: Reranker = LexicalOverlapReranker()


def rerank_with_fallback(
    query: str,
    candidates: list[RerankCandidate],
    top_k: int,
    *,
    enabled: bool = True,
    reranker: Reranker | None = None,
) -> RerankOutcome:
    """执行重排序；不可用或失败时降级为原检索排序（PRD 10.4）。"""
    fallback_ids = [c.chunk_id for c in candidates[:top_k]]
    if not enabled or not candidates:
        return RerankOutcome(
            ordered_ids=fallback_ids,
            scores={},
            reranked=False,
            degraded=False,
        )

    active_reranker = reranker or DEFAULT_RERANKER
    try:
        ranked = active_reranker.rerank(query, candidates, top_k)
        scores = {item.chunk_id: item.score for item in ranked}
        ordered = [item.chunk_id for item in ranked]
        seen = set(ordered)
        for cand in candidates:
            if len(ordered) >= top_k:
                break
            if cand.chunk_id not in seen:
                ordered.append(cand.chunk_id)
                seen.add(cand.chunk_id)
        return RerankOutcome(
            ordered_ids=ordered[:top_k],
            scores=scores,
            reranked=True,
            degraded=False,
            reranker_name=active_reranker.name,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("reranker %s degraded: %s", active_reranker.name, exc)
        return RerankOutcome(
            ordered_ids=fallback_ids,
            scores={},
            reranked=False,
            degraded=True,
            degrade_reason=str(exc),
            reranker_name=active_reranker.name,
        )
