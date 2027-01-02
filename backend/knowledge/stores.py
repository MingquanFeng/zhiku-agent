"""向量存储与全文索引实现（M-05，PRD 8.4/8.5/29.1）。

包含：
- VectorStore / FullTextIndex 统一接口
- SqliteVecStore（sqlite-vec vec0 虚拟表）
- SqliteFtsStore（SQLite FTS5，支持中英文与代码符号检索）
"""

import re
import struct
from abc import ABC, abstractmethod
from dataclasses import dataclass

import sqlite_vec
from sqlalchemy.engine import Engine

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]")
_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]{2,}")
_ZH_STOP_CHARS = frozenset("的了吗呢吧啊呀哦是有在和与或及跟把被让给向从到对为以哪什么怎谁几多")


@dataclass
class VectorMatch:
    vec_rowid: int
    distance: float


@dataclass
class FtsMatch:
    chunk_id: int
    bm25_score: float


class VectorStore(ABC):
    """向量存储统一接口（PRD 8.4）：写入/删除/KNN/持久化。"""

    @abstractmethod
    def ensure_table(self, table: str, dim: int) -> None: ...

    @abstractmethod
    def drop_table(self, table: str) -> None: ...

    @abstractmethod
    def upsert(self, table: str, rowid: int, vector: list[float]) -> None: ...

    @abstractmethod
    def delete(self, table: str, rowids: list[int]) -> None: ...

    @abstractmethod
    def count(self, table: str) -> int: ...

    @abstractmethod
    def search(
        self, table: str, query_vector: list[float], limit: int = 20
    ) -> list[VectorMatch]: ...


class FullTextIndex(ABC):
    """全文索引统一接口（PRD 8.5 / 29.1）。"""

    @abstractmethod
    def ensure_table(self, table: str) -> None: ...

    @abstractmethod
    def drop_table(self, table: str) -> None: ...

    @abstractmethod
    def upsert(
        self, table: str, chunk_id: int, *, title: str, file_name: str, content: str
    ) -> None: ...

    @abstractmethod
    def delete(self, table: str, chunk_ids: list[int]) -> None: ...

    @abstractmethod
    def count(self, table: str) -> int: ...

    @abstractmethod
    def search(self, table: str, query: str, limit: int = 20) -> list[FtsMatch]: ...


def _f32(vector: list[float]) -> bytes:
    return struct.pack(f"{len(vector)}f", *vector)


class SqliteVecStore(VectorStore):
    """基于 sqlite-vec 的本地向量存储；每个索引版本独立一张表。"""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def _connect(self):
        conn = self.engine.raw_connection()
        conn.enable_load_extension(True)
        try:
            sqlite_vec.load(conn)
        finally:
            conn.enable_load_extension(False)
        return conn

    def ensure_table(self, table: str, dim: int) -> None:
        conn = self._connect()
        try:
            conn.cursor().execute(
                f"CREATE VIRTUAL TABLE IF NOT EXISTS {table} USING vec0(embedding float[{int(dim)}])"
            )
            conn.commit()
        finally:
            conn.close()

    def drop_table(self, table: str) -> None:
        conn = self._connect()
        try:
            conn.cursor().execute(f"DROP TABLE IF EXISTS {table}")
            conn.commit()
        finally:
            conn.close()

    def upsert(self, table: str, rowid: int, vector: list[float]) -> None:
        conn = self._connect()
        try:
            cur = conn.cursor()
            cur.execute(f"DELETE FROM {table} WHERE rowid = ?", (rowid,))
            cur.execute(
                f"INSERT INTO {table}(rowid, embedding) VALUES (?, ?)",
                (rowid, _f32(vector)),
            )
            conn.commit()
        finally:
            conn.close()

    def upsert_many(self, table: str, items: list[tuple[int, list[float]]]) -> None:
        if not items:
            return
        conn = self._connect()
        try:
            cur = conn.cursor()
            cur.executemany(f"DELETE FROM {table} WHERE rowid = ?", [(r,) for r, _ in items])
            cur.executemany(
                f"INSERT INTO {table}(rowid, embedding) VALUES (?, ?)",
                [(r, _f32(vec)) for r, vec in items],
            )
            conn.commit()
        finally:
            conn.close()

    def delete(self, table: str, rowids: list[int]) -> None:
        if not rowids:
            return
        conn = self._connect()
        try:
            conn.cursor().executemany(
                f"DELETE FROM {table} WHERE rowid = ?", [(r,) for r in rowids]
            )
            conn.commit()
        finally:
            conn.close()

    def count(self, table: str) -> int:
        conn = self._connect()
        try:
            row = conn.cursor().execute(f"SELECT count(*) FROM {table}").fetchone()
            return int(row[0])
        finally:
            conn.close()

    def search(
        self, table: str, query_vector: list[float], limit: int = 20
    ) -> list[VectorMatch]:
        conn = self._connect()
        try:
            rows = (
                conn.cursor()
                .execute(
                    f"SELECT rowid, distance FROM {table} "
                    "WHERE embedding MATCH ? ORDER BY distance LIMIT ?",
                    (_f32(query_vector), limit),
                )
                .fetchall()
            )
            return [VectorMatch(vec_rowid=int(r[0]), distance=float(r[1])) for r in rows]
        finally:
            conn.close()


def tokenize_for_fts(text: str) -> str:
    """将文本转换为适合 FTS5 unicode61 索引的 token 序列（含中文单字与相邻双字词组，Spec 0020）。"""
    if not text:
        return ""
    base = _TOKEN_RE.findall(text)
    bigrams: list[str] = []
    for run in _CJK_RUN_RE.findall(text):
        for i in range(len(run) - 1):
            bigrams.append(run[i : i + 2])
    return " ".join([*base, *bigrams])


def build_fts_query(query: str, operator: str = "OR", *, drop_stopwords: bool = False) -> str:
    """构造安全的 FTS5 MATCH 表达式（融合中文双字词元提升词组 BM25 精度）。"""
    bigrams: list[str] = []
    for run in _CJK_RUN_RE.findall(query):
        cleaned_run = "".join(ch for ch in run if ch not in _ZH_STOP_CHARS) if drop_stopwords else run
        if len(cleaned_run) >= 2:
            for i in range(len(cleaned_run) - 1):
                bigrams.append(cleaned_run[i : i + 2])

    tokens = _TOKEN_RE.findall(query)
    if drop_stopwords:
        filtered = [t for t in tokens if t not in _ZH_STOP_CHARS]
        if filtered:
            tokens = filtered

    merged = [*bigrams, *tokens] if operator == "OR" else (bigrams + [t for t in tokens if not ("\u4e00" <= t <= "\u9fff")] or tokens)
    if not merged:
        return ""
    seen: set[str] = set()
    unique: list[str] = []
    for tok in merged:
        low = tok.lower()
        if low not in seen:
            seen.add(low)
            unique.append(f'"{tok}"')
    joiner = f" {operator} "
    return joiner.join(unique)


class SqliteFtsStore(FullTextIndex):
    """基于 SQLite FTS5 的本地全文索引。"""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def _connect(self):
        return self.engine.raw_connection()

    def ensure_table(self, table: str) -> None:
        conn = self._connect()
        try:
            conn.cursor().execute(
                f"CREATE VIRTUAL TABLE IF NOT EXISTS {table} "
                "USING fts5(title, file_name, content, tokenize=\"unicode61 tokenchars '_'\")"
            )
            conn.commit()
        finally:
            conn.close()

    def drop_table(self, table: str) -> None:
        conn = self._connect()
        try:
            conn.cursor().execute(f"DROP TABLE IF EXISTS {table}")
            conn.commit()
        finally:
            conn.close()

    def upsert(
        self, table: str, chunk_id: int, *, title: str, file_name: str, content: str
    ) -> None:
        conn = self._connect()
        try:
            cur = conn.cursor()
            cur.execute(f"DELETE FROM {table} WHERE rowid = ?", (chunk_id,))
            cur.execute(
                f"INSERT INTO {table}(rowid, title, file_name, content) VALUES (?, ?, ?, ?)",
                (
                    chunk_id,
                    tokenize_for_fts(title),
                    tokenize_for_fts(file_name),
                    tokenize_for_fts(content),
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def upsert_many(
        self, table: str, rows: list[tuple[int, str, str, str]]
    ) -> None:
        if not rows:
            return
        conn = self._connect()
        try:
            cur = conn.cursor()
            cur.executemany(f"DELETE FROM {table} WHERE rowid = ?", [(r[0],) for r in rows])
            cur.executemany(
                f"INSERT INTO {table}(rowid, title, file_name, content) VALUES (?, ?, ?, ?)",
                [
                    (
                        cid,
                        tokenize_for_fts(title),
                        tokenize_for_fts(fname),
                        tokenize_for_fts(content),
                    )
                    for cid, title, fname, content in rows
                ],
            )
            conn.commit()
        finally:
            conn.close()

    def delete(self, table: str, chunk_ids: list[int]) -> None:
        if not chunk_ids:
            return
        conn = self._connect()
        try:
            conn.cursor().executemany(
                f"DELETE FROM {table} WHERE rowid = ?", [(c,) for c in chunk_ids]
            )
            conn.commit()
        finally:
            conn.close()

    def count(self, table: str) -> int:
        conn = self._connect()
        try:
            row = conn.cursor().execute(f"SELECT count(*) FROM {table}").fetchone()
            return int(row[0])
        finally:
            conn.close()

    def search(self, table: str, query: str, limit: int = 20) -> list[FtsMatch]:
        or_expr = build_fts_query(query, operator="OR", drop_stopwords=True)
        if not or_expr:
            return []
        and_expr = build_fts_query(query, operator="AND", drop_stopwords=True)
        conn = self._connect()
        try:
            cur = conn.cursor()
            matches: list[FtsMatch] = []
            seen_ids: set[int] = set()
            if and_expr and and_expr != or_expr:
                and_rows = cur.execute(
                    f"SELECT rowid, -bm25({table}, 2.0, 1.5, 1.0) AS score "
                    f"FROM {table} WHERE {table} MATCH ? "
                    "ORDER BY score DESC LIMIT ?",
                    (and_expr, limit),
                ).fetchall()
                for r in and_rows:
                    cid = int(r[0])
                    seen_ids.add(cid)
                    matches.append(FtsMatch(chunk_id=cid, bm25_score=float(r[1])))

            if len(matches) < limit:
                or_rows = cur.execute(
                    f"SELECT rowid, -bm25({table}, 2.0, 1.5, 1.0) AS score "
                    f"FROM {table} WHERE {table} MATCH ? "
                    "ORDER BY score DESC LIMIT ?",
                    (or_expr, limit),
                ).fetchall()
                for r in or_rows:
                    cid = int(r[0])
                    if cid in seen_ids:
                        continue
                    seen_ids.add(cid)
                    matches.append(FtsMatch(chunk_id=cid, bm25_score=float(r[1])))
                    if len(matches) >= limit:
                        break
            return matches
        finally:
            conn.close()
