"""知识库评估接口（M-17，PRD 25.6/25.7）。"""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.db import get_db
from backend.evaluation import runner
from backend.evaluation.models import EvalCase, EvalRun

router = APIRouter(prefix="/api/v1/evaluations", tags=["evaluations"])


class EvalCaseCreate(BaseModel):
    knowledge_base_id: int
    case_code: str = Field(min_length=1, max_length=64)
    category: Literal["retrieval", "qa", "abstention", "safety"] = "qa"
    query: str = Field(min_length=1)
    expected_keywords: list[str] = Field(default_factory=list)
    expect_abstention: bool = False


class EvalCaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    knowledge_base_id: int
    case_code: str
    category: str
    query: str
    expected_keywords: list | None
    expect_abstention: bool
    created_at: datetime


class SeedRequest(BaseModel):
    knowledge_base_id: int


class EvalRunRequest(BaseModel):
    knowledge_base_id: int
    strategy: Literal["hybrid", "keyword", "vector"] = "hybrid"


class EvalRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    knowledge_base_id: int
    strategy: str
    model_name: str
    chunk_strategy: str
    total_cases: int
    passed_cases: int
    hit_rate_at_5: float
    mrr: float
    citation_validity: float
    abstention_accuracy: float
    avg_latency_ms: float
    details: list | None
    created_at: datetime


@router.get("/cases", response_model=list[EvalCaseOut])
def list_cases(
    knowledge_base_id: int, db: Session = Depends(get_db)
) -> list[EvalCase]:
    return list(
        db.scalars(
            select(EvalCase)
            .where(EvalCase.knowledge_base_id == knowledge_base_id)
            .order_by(EvalCase.id)
        )
    )


@router.post("/cases", response_model=EvalCaseOut, status_code=status.HTTP_201_CREATED)
def create_case(payload: EvalCaseCreate, db: Session = Depends(get_db)) -> EvalCase:
    case = EvalCase(**payload.model_dump())
    db.add(case)
    db.commit()
    db.refresh(case)
    return case


@router.post("/cases/seed", response_model=list[EvalCaseOut])
def seed_cases(payload: SeedRequest, db: Session = Depends(get_db)) -> list[EvalCase]:
    try:
        return runner.seed_default_cases(db, payload.knowledge_base_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/run", response_model=EvalRunOut, status_code=status.HTTP_201_CREATED)
def execute_eval(payload: EvalRunRequest, db: Session = Depends(get_db)) -> EvalRun:
    try:
        return runner.run_evaluation(
            db, kb_id=payload.knowledge_base_id, strategy=payload.strategy
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.get("/runs", response_model=list[EvalRunOut])
def list_eval_runs(
    knowledge_base_id: int, db: Session = Depends(get_db)
) -> list[EvalRun]:
    return list(
        db.scalars(
            select(EvalRun)
            .where(EvalRun.knowledge_base_id == knowledge_base_id)
            .order_by(EvalRun.id.desc())
        )
    )
