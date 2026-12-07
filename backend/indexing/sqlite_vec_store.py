"""sqlite-vec 向量存储实现（M-05）。

向量与业务数据同库（SQLite vec0 虚拟表），零外部服务，本地优先。
每个索引版本一张向量表：idx_v{version}_kb{kb_id}（PRD 8.4 模型隔离约束）。
"""

import struct

import sqlite_vec
from sqlalchemy.engine import Engine

from backend.indexing.base import VectorMatch, VectorStore


def _f32(vector: list[float]) -> bytes:
    return struct.pack(f"{len(vector)}f", *vector)


class SqliteVecStore(VectorStore):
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
            cursor = conn.cursor()
            cursor.execute(  # 表名由内部 index_version 生成，非用户输入
                f"CREATE VIRTUAL TABLE IF NOT EXISTS {table} USING vec0(embedding float[{int(dim)}])"
            )
            conn.commit()
        finally:
            conn.close()

    def drop_table(self, table: str) -> None:
        conn = self._connect()
        try:
            cursor = conn.cursor()
            cursor.execute(f"DROP TABLE IF EXISTS {table}")
            conn.commit()
        finally:
            conn.close()

    def upsert(self, table: str, rowid: int, vector: list[float]) -> None:
        conn = self._connect()
        try:
            cursor = conn.cursor()
            cursor.execute(
                f"DELETE FROM {table} WHERE rowid = ?", (rowid,)
            )
            cursor.execute(
                f"INSERT INTO {table}(rowid, embedding) VALUES (?, ?)",
                (rowid, _f32(vector)),
            )
            conn.commit()
        finally:
            conn.close()

    def delete(self, table: str, rowids: list[int]) -> None:
        if not rowids:
            return
        conn = self._connect()
        try:
            cursor = conn.cursor()
            cursor.executemany(
                f"DELETE FROM {table} WHERE rowid = ?",
                [(r,) for r in rowids],
            )
            conn.commit()
        finally:
            conn.close()

    def count(self, table: str) -> int:
        conn = self._connect()
        try:
            cursor = conn.cursor()
            row = cursor.execute(f"SELECT count(*) FROM {table}").fetchone()
            return int(row[0])
        finally:
            conn.close()

    def search(
        self, table: str, query_vector: list[float], limit: int = 20
    ) -> list[VectorMatch]:
        conn = self._connect()
        try:
            cursor = conn.cursor()
            rows = cursor.execute(
                f"SELECT rowid, distance FROM {table} "
                "WHERE embedding MATCH ? ORDER BY distance LIMIT ?",
                (_f32(query_vector), limit),
            ).fetchall()
            return [VectorMatch(vec_rowid=int(r[0]), distance=float(r[1])) for r in rows]
        finally:
            conn.close()
