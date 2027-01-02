"""学习辅助接口（M-12，PRD 18.2～18.7）。"""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.db import get_db
from backend.learning import service as learning_service
from backend.learning.models import LearningItem, LearningPlan, ReviewCard

router = APIRouter(prefix="/api/v1/learning", tags=["learning"])


class LearningPlanCreate(BaseModel):
    knowledge_base_id: int
    goal: str = Field(min_length=1, max_length=500)
    level: Literal["beginner", "intermediate", "advanced"] = "intermediate"


class LearningItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    plan_id: int
    title: str
    summary: str
    source_chunk_id: int | None
    status: str
    mastery_score: int


class ReviewCardOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    knowledge_base_id: int
    plan_id: int
    learning_item_id: int | None
    question: str
    answer: str
    source_chunk_id: int | None
    review_count: int
    correct_count: int
    last_reviewed_at: datetime | None
    next_review_at: datetime


class LearningPlanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    knowledge_base_id: int
    goal: str
    level: str
    status: str
    created_at: datetime
    items: list[LearningItemOut]
    cards: list[ReviewCardOut]


class ReviewSubmitRequest(BaseModel):
    correct: bool = True
    rating: Literal["again", "hard", "good", "easy"] | None = None


class FreeAnswerEvaluateRequest(BaseModel):
    user_answer: str = Field(max_length=4000)


@router.post("/plans", response_model=LearningPlanOut, status_code=status.HTTP_201_CREATED)
def create_plan(
    payload: LearningPlanCreate, db: Session = Depends(get_db)
) -> LearningPlan:
    try:
        return learning_service.generate_learning_plan(
            db,
            knowledge_base_id=payload.knowledge_base_id,
            goal=payload.goal,
            level=payload.level,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.get("/plans", response_model=list[LearningPlanOut])
def list_plans(
    knowledge_base_id: int | None = None, db: Session = Depends(get_db)
) -> list[LearningPlan]:
    stmt = select(LearningPlan).order_by(LearningPlan.created_at.desc(), LearningPlan.id.desc())
    if knowledge_base_id is not None:
        stmt = stmt.where(LearningPlan.knowledge_base_id == knowledge_base_id)
    return list(db.scalars(stmt))


@router.post("/cards/{card_id}/review", response_model=ReviewCardOut)
def submit_review(
    card_id: int, payload: ReviewSubmitRequest, db: Session = Depends(get_db)
) -> ReviewCard:
    try:
        return learning_service.submit_card_review(
            db, card_id, correct=payload.correct, rating=payload.rating
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/cards/{card_id}/evaluate")
def evaluate_card_answer(
    card_id: int, payload: FreeAnswerEvaluateRequest, db: Session = Depends(get_db)
) -> dict:
    try:
        return learning_service.evaluate_free_answer(db, card_id, payload.user_answer)
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.get("/cards/{card_id}/fsrs")
def read_card_fsrs(card_id: int, db: Session = Depends(get_db)) -> dict:
    return learning_service.get_card_fsrs_state(db, card_id)
