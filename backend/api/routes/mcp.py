"""MCP Streamable HTTP 端点（JSON-RPC 2.0，供本地桌面客户端如阿序接入）。"""

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from backend.core.db import get_db
from backend.mcp_server import handle_mcp_request

router = APIRouter(tags=["mcp"])


def _parse_allowed_kbs(raw: str | None) -> list[int] | None:
    if not raw or not raw.strip():
        return None
    try:
        ids = [int(x.strip()) for x in raw.split(",") if x.strip()]
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invalid allowed_kbs") from exc
    return ids or None


@router.post("/mcp")
async def mcp_endpoint(
    request: Request,
    allowed_kbs: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> Response:
    """处理 MCP Streamable HTTP JSON-RPC 2.0 请求（支持单条与批量）。"""
    try:
        payload = await request.json()
    except Exception as exc:  # noqa: BLE001
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Parse error"},
            },
        )

    allowed = _parse_allowed_kbs(allowed_kbs)

    if isinstance(payload, list):
        responses = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            resp = handle_mcp_request(item, db, allowed_kb_ids=allowed)
            if item.get("id") is not None:
                responses.append(resp)
        if not responses:
            return Response(status_code=status.HTTP_202_ACCEPTED)
        return JSONResponse(content=responses)

    if not isinstance(payload, dict):
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "Invalid Request"},
            },
        )

    if payload.get("id") is None:
        return Response(status_code=status.HTTP_202_ACCEPTED)

    resp = handle_mcp_request(payload, db, allowed_kb_ids=allowed)
    return JSONResponse(content=resp)


@router.get("/mcp")
async def mcp_get_probe() -> Response:
    """Streamable HTTP 规范允许在不支持服务端 SSE 流时返回 405。"""
    return Response(status_code=status.HTTP_405_METHOD_NOT_ALLOWED)
