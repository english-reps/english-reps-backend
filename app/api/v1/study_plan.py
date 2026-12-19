import time
import uuid
from datetime import UTC, datetime

import httpx
from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import APIError
from app.core.security import current_user, digest
from app.db.session import get_db
from app.models.entities import AuthAttempt, StudyPlan, User
from app.schemas.contracts import (
    StudyPlanGenerateIn,
    StudyPlanOut,
    StudyPlanStatusOut,
    StudyPlanTasksUpdate,
)
from app.services.study_plan import (
    generate_study_plan_with_gemini,
    summarize_user_learning_history,
)

router = APIRouter(prefix="/study-plan", tags=["study-plan"])


def get_gemini_transport() -> httpx.AsyncBaseTransport | None:
    return None


async def _limit_generation(
    user_id: uuid.UUID, db: AsyncSession, settings: Settings
) -> None:
    window = int(time.time()) // 900
    scope = digest(f"study-plan:{user_id}")
    statement = insert(AuthAttempt).values(scope=scope, window=window, count=1)
    count = await db.scalar(
        statement.on_conflict_do_update(
            index_elements=["scope", "window"], set_={"count": AuthAttempt.count + 1}
        ).returning(AuthAttempt.count)
    )
    await db.execute(delete(AuthAttempt).where(AuthAttempt.window < window - 1))
    await db.commit()
    if count and count > settings.study_plan_limit:
        raise APIError(429, "study_plan_rate_limited", "短時間內生成次數過多，請稍後再試。")


def _canonical_task_ids(plan: StudyPlan) -> list[str]:
    ordered: list[str] = []
    weeks = plan.plan_data.get("weeks", [])
    if isinstance(weeks, list):
        for week in weeks:
            if not isinstance(week, dict):
                continue
            tasks = week.get("tasks", [])
            if isinstance(tasks, list):
                for task in tasks:
                    if isinstance(task, dict) and isinstance(task.get("id"), str):
                        ordered.append(task["id"])
    return ordered


@router.get("", response_model=StudyPlanStatusOut)
async def get_study_plan(
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> StudyPlanStatusOut:
    plan = await db.scalar(select(StudyPlan).where(StudyPlan.user_id == user.id))
    return StudyPlanStatusOut(
        plan=StudyPlanOut.model_validate(plan) if plan is not None else None,
        gemini_configured=settings.gemini_api_key is not None,
    )


@router.post("/generate")
async def generate_study_plan(
    payload: StudyPlanGenerateIn,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    transport: httpx.AsyncBaseTransport | None = Depends(get_gemini_transport),
) -> dict[str, StudyPlanOut]:
    if settings.gemini_api_key is None:
        raise APIError(
            503,
            "gemini_not_configured",
            "後端尚未設定 GEMINI_API_KEY，請補上環境變數後再生成讀書計畫。",
        )
    await _limit_generation(user.id, db, settings)
    site_summary = (
        await summarize_user_learning_history(db, user.id) if payload.use_site_history else None
    )
    plan_data = await generate_study_plan_with_gemini(
        payload,
        api_key=settings.gemini_api_key.get_secret_value(),
        model_name=settings.gemini_model,
        site_summary=site_summary,
        transport=transport,
    )

    now = datetime.now(UTC)
    plan = await db.scalar(select(StudyPlan).where(StudyPlan.user_id == user.id))
    if plan is None:
        plan = StudyPlan(
            user_id=user.id,
            current_score=payload.current_score,
            target_score=payload.target_score,
            duration_value=payload.duration_value,
            duration_unit=payload.duration_unit,
            duration_weeks=payload.duration_weeks,
            daily_minutes=payload.daily_minutes,
            weak_areas=list(payload.weak_areas),
            use_site_history=payload.use_site_history,
            notes=payload.notes,
            plan_data=plan_data.model_dump(),
            completed_task_ids=[],
            model_name=settings.gemini_model,
            created_at=now,
            updated_at=now,
        )
        db.add(plan)
    else:
        plan.current_score = payload.current_score
        plan.target_score = payload.target_score
        plan.duration_value = payload.duration_value
        plan.duration_unit = payload.duration_unit
        plan.duration_weeks = payload.duration_weeks
        plan.daily_minutes = payload.daily_minutes
        plan.weak_areas = list(payload.weak_areas)
        plan.use_site_history = payload.use_site_history
        plan.notes = payload.notes
        plan.plan_data = plan_data.model_dump()
        plan.completed_task_ids = []
        plan.model_name = settings.gemini_model
        plan.updated_at = now
    await db.commit()
    await db.refresh(plan)
    return {"plan": StudyPlanOut.model_validate(plan)}


@router.patch("/tasks")
async def update_study_plan_tasks(
    payload: StudyPlanTasksUpdate,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, StudyPlanOut]:
    plan = await db.scalar(select(StudyPlan).where(StudyPlan.user_id == user.id))
    if plan is None:
        raise APIError(404, "study_plan_not_found", "目前尚無讀書計畫。")
    canonical_ids = _canonical_task_ids(plan)
    valid_set = set(canonical_ids)
    requested_set = set(payload.completed_task_ids)
    if not requested_set.issubset(valid_set):
        raise APIError(422, "invalid_task_id", "包含無效的任務編號。")
    plan.completed_task_ids = [task_id for task_id in canonical_ids if task_id in requested_set]
    plan.updated_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(plan)
    return {"plan": StudyPlanOut.model_validate(plan)}


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def delete_study_plan(
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    plan = await db.scalar(select(StudyPlan).where(StudyPlan.user_id == user.id))
    if plan is None:
        raise APIError(404, "study_plan_not_found", "目前尚無讀書計畫。")
    await db.delete(plan)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
