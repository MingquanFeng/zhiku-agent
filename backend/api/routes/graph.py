"""知识图谱接口（M-11，PRD 17.5）。"""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.core.db import get_db
from backend.notes import graph as graph_service
from backend.notes.models import KnowledgeEdge

router = APIRouter(prefix="/api/v1/graph", tags=["graph"])


class GraphBuildRequest(BaseModel):
    knowledge_base_id: int


class EdgeCreateRequest(BaseModel):
    knowledge_base_id: int
    source_node_id: int
    target_node_id: int
    relation_type: Literal["belongs_to", "related", "references", "depends_on"] = "related"


class EdgeStatusUpdate(BaseModel):
    status: Literal["suggested", "confirmed"]


@router.get("")
def read_graph(
    knowledge_base_id: int,
    query: str | None = None,
    db: Session = Depends(get_db),
) -> dict:
    return graph_service.get_kb_graph(db, knowledge_base_id, query=query)


@router.post("/build")
def build_graph(payload: GraphBuildRequest, db: Session = Depends(get_db)) -> dict:
    try:
        return graph_service.build_kb_graph(db, payload.knowledge_base_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/edges", status_code=status.HTTP_201_CREATED)
def create_edge(payload: EdgeCreateRequest, db: Session = Depends(get_db)) -> dict:
    edge = graph_service._ensure_edge(
        db,
        kb_id=payload.knowledge_base_id,
        source_id=payload.source_node_id,
        target_id=payload.target_node_id,
        relation_type=payload.relation_type,
        status="confirmed",
    )
    db.commit()
    return {
        "id": edge.id,
        "source_node_id": edge.source_node_id,
        "target_node_id": edge.target_node_id,
        "relation_type": edge.relation_type,
        "status": edge.status,
    }


@router.patch("/edges/{edge_id}")
def update_edge_status(
    edge_id: int, payload: EdgeStatusUpdate, db: Session = Depends(get_db)
) -> dict:
    edge = db.get(KnowledgeEdge, edge_id)
    if edge is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "edge not found")
    edge.status = payload.status
    db.commit()
    return {
        "id": edge.id,
        "source_node_id": edge.source_node_id,
        "target_node_id": edge.target_node_id,
        "relation_type": edge.relation_type,
        "status": edge.status,
    }
