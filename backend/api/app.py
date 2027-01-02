"""API 入口：FastAPI 应用装配（M-19）。

架构约束（PRD 29.2）：
- UI 不直接访问向量数据库，所有访问经由本层与业务模块。
- 本地服务默认不对外网开放。
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.api.routes import (
    citations,
    documents,
    evaluation,
    graph,
    knowledge_bases,
    learning,
    mcp,
    memories,
    notes,
    retrieval,
    runs,
    sessions,
    settings,
)

app = FastAPI(
    title="zhiku-agent API",
    version="0.1.0",
    description="个人知识库 Agent 本地服务",
)

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^(https?://(localhost|127\.0\.0\.1)(:\d+)?|tauri://localhost|https://tauri\.localhost)$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(knowledge_bases.router)
app.include_router(documents.router)
app.include_router(retrieval.router)
app.include_router(runs.router)
app.include_router(sessions.router)
app.include_router(citations.router)
app.include_router(settings.router)
app.include_router(notes.router)
app.include_router(memories.router)
app.include_router(learning.router)
app.include_router(graph.router)
app.include_router(evaluation.router)
app.include_router(mcp.router)


@app.get("/api/v1/health")
async def health() -> dict[str, str]:
    """系统健康检查（M-14）。"""
    return {"status": "ok"}
