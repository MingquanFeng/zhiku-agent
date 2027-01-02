"""zhiku-agent 标准 MCP Server（stdio JSON-RPC 2.0，PRD 第 34 章）。

提供受 allowed_kb_ids 严格隔离的知识库只读/受控工具：
- search_knowledge: 混合检索个人知识库
- read_document: 读取授权知识库内的文档片段
- save_note: 沉淀知识笔记（标记 origin_type，不修改原始资料）
- run_research: 执行多轮深度研究并返回带引用报告
"""

import argparse
import json
import re
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.agent.runtime import execute_qa_run
from backend.agent.tools import KnowledgeToolbox
from backend.core.db import get_session_factory
from backend.knowledge.models import Chunk, Document, KnowledgeBase
from backend.notes.models import Note

_INJECTION_TAG_RE = re.compile(r"</?(?:IMPORTANT|SYSTEM|INSTRUCTION)[^>]*>", re.IGNORECASE)


def sanitize_description(text: str) -> str:
    """清洗工具描述中的伪造系统覆盖标签（OWASP MCP03）。"""
    return _INJECTION_TAG_RE.sub("", text).strip()


TOOLS_SPEC = [
    {
        "name": "list_knowledge_bases",
        "description": sanitize_description("列出当前授权可访问的个人知识库（含 ID、名称与文档数）。"),
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "search_knowledge",
        "description": sanitize_description("在授权个人知识库中执行混合检索，返回带来源定位的片段。"),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "knowledge_base_id": {"type": "integer"},
                "top_k": {"type": "integer", "default": 5},
            },
            "required": ["query", "knowledge_base_id"],
        },
    },
    {
        "name": "read_document",
        "description": sanitize_description("读取授权知识库内指定文档的解析片段内容。"),
        "inputSchema": {
            "type": "object",
            "properties": {"document_id": {"type": "integer"}},
            "required": ["document_id"],
        },
    },
    {
        "name": "save_note",
        "description": sanitize_description("将研究或整理结论保存为知识笔记（与原始资料隔离）。"),
        "inputSchema": {
            "type": "object",
            "properties": {
                "knowledge_base_id": {"type": "integer"},
                "title": {"type": "string"},
                "content": {"type": "string"},
                "origin_type": {
                    "type": "string",
                    "enum": ["user_note", "agent_summary", "agent_research"],
                    "default": "agent_summary",
                },
            },
            "required": ["knowledge_base_id", "title", "content"],
        },
    },
    {
        "name": "run_research",
        "description": sanitize_description("围绕复杂问题在授权知识库内执行多轮检索并生成带引用研究报告。"),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "knowledge_base_id": {"type": "integer"},
                "max_steps": {"type": "integer", "default": 4},
            },
            "required": ["query", "knowledge_base_id"],
        },
    },
]


def _ok_result(req_id, payload: dict) -> dict:
    return {"jsonrpc": "2.0", "id": req_id, "result": payload}


def _tool_text(req_id, data: object, *, is_error: bool = False) -> dict:
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
    return _ok_result(
        req_id,
        {"content": [{"type": "text", "text": text}], "isError": is_error},
    )


def handle_mcp_request(
    req: dict,
    db: Session,
    *,
    allowed_kb_ids: list[int] | None = None,
) -> dict:
    """处理单条 MCP JSON-RPC 2.0 请求（可直接在测试中同步调用）。"""
    req_id = req.get("id")
    method = req.get("method")
    params = req.get("params") or {}

    if method == "initialize":
        client_ver = params.get("protocolVersion")
        ver = (
            client_ver
            if isinstance(client_ver, str)
            and client_ver in {"2024-11-05", "2025-03-26", "2025-06-18"}
            else "2024-11-05"
        )
        return _ok_result(
            req_id,
            {
                "protocolVersion": ver,
                "serverInfo": {"name": "zhiku-agent-mcp", "version": "0.1.0"},
                "capabilities": {"tools": {}},
            },
        )
    if method == "ping":
        return _ok_result(req_id, {})
    if isinstance(method, str) and method.startswith("notifications/"):
        return _ok_result(req_id, {})
    if method == "tools/list":
        return _ok_result(req_id, {"tools": TOOLS_SPEC})
    if method != "tools/call":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }

    name = params.get("name")
    args = params.get("arguments") or {}

    def _check_kb(kb_id: int) -> str | None:
        if allowed_kb_ids is not None and kb_id not in allowed_kb_ids:
            return f"access denied: knowledge_base_id={kb_id} is outside allowed scope"
        if db.get(KnowledgeBase, kb_id) is None:
            return f"knowledge base {kb_id} not found"
        return None

    if name == "list_knowledge_bases":
        stmt = select(KnowledgeBase).where(KnowledgeBase.is_archived.is_(False))
        if allowed_kb_ids is not None:
            stmt = stmt.where(KnowledgeBase.id.in_(allowed_kb_ids))
        kbs = list(db.scalars(stmt.order_by(KnowledgeBase.updated_at.desc())))
        return _tool_text(
            req_id,
            [
                {
                    "id": kb.id,
                    "name": kb.name,
                    "description": kb.description,
                    "document_count": kb.document_count,
                    "chunk_count": kb.chunk_count,
                    "index_status": kb.index_status,
                }
                for kb in kbs
            ],
        )

    if name == "search_knowledge":
        kb_id = int(args["knowledge_base_id"])
        if err := _check_kb(kb_id):
            return _tool_text(req_id, err, is_error=True)
        hits = KnowledgeToolbox(db, [kb_id]).search_knowledge(
            str(args["query"]), top_k=int(args.get("top_k", 5))
        )
        return _tool_text(
            req_id,
            [
                {
                    "chunk_id": h.chunk_id,
                    "document_id": h.document_id,
                    "content": h.content,
                    "score": h.retrieval_score,
                }
                for h in hits
            ],
        )

    if name == "read_document":
        doc_id = int(args["document_id"])
        max_chars = max(500, min(int(args.get("max_chars", 16000)), 60000))
        doc = db.get(Document, doc_id)
        if doc is None:
            return _tool_text(req_id, f"document {doc_id} not found", is_error=True)
        if err := _check_kb(doc.knowledge_base_id):
            return _tool_text(req_id, err, is_error=True)
        stmt = select(Chunk).where(Chunk.document_id == doc_id)
        if doc.current_version_id is not None:
            stmt = stmt.where(Chunk.document_version_id == doc.current_version_id)
        chunks = list(db.scalars(stmt.order_by(Chunk.chunk_index)))
        selected_texts: list[str] = []
        used = 0
        truncated = False
        for c in chunks:
            if bool((c.metadata_ or {}).get("is_parent")):
                continue
            if used + len(c.content) > max_chars and selected_texts:
                truncated = True
                break
            selected_texts.append(c.content)
            used += len(c.content)
        return _tool_text(
            req_id,
            {
                "document_id": doc.id,
                "title": doc.title,
                "truncated": truncated,
                "chunks": selected_texts,
            },
        )

    if name == "save_note":
        kb_id = int(args["knowledge_base_id"])
        if err := _check_kb(kb_id):
            return _tool_text(req_id, err, is_error=True)
        note = Note(
            knowledge_base_id=kb_id,
            title=str(args["title"])[:300],
            content=str(args["content"]),
            origin_type=str(args.get("origin_type", "agent_summary")),
            tags=[],
            source_citation_ids=[],
        )
        db.add(note)
        db.commit()
        db.refresh(note)
        return _tool_text(req_id, {"note_id": note.id, "title": note.title})

    if name == "run_research":
        kb_id = int(args["knowledge_base_id"])
        if err := _check_kb(kb_id):
            return _tool_text(req_id, err, is_error=True)
        res = execute_qa_run(
            db,
            query=str(args["query"]),
            knowledge_base_ids=[kb_id],
            mode="research",
            max_steps=int(args.get("max_steps", 4)),
        )
        return _tool_text(
            req_id,
            {
                "run_id": res.run.id,
                "answer": res.run.final_answer,
                "citations": [c.id for c in res.citations],
            },
        )

    return _tool_text(req_id, f"unknown tool: {name}", is_error=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="zhiku-agent MCP stdio server")
    parser.add_argument(
        "--allowed-kbs",
        type=str,
        default="",
        help="逗号分隔的授权知识库 ID 白名单（留空表示不限制）",
    )
    ns = parser.parse_args()
    allowed = (
        [int(x.strip()) for x in ns.allowed_kbs.split(",") if x.strip()]
        if ns.allowed_kbs.strip()
        else None
    )
    factory = get_session_factory()
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        req = json.loads(raw)
        with factory() as db:
            resp = handle_mcp_request(req, db, allowed_kb_ids=allowed)
        if req.get("id") is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
