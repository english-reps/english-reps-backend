import json
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from app.api.v1.study_plan import get_gemini_transport
from app.core.config import Settings, get_settings
from app.db.session import Session
from app.main import app
from app.models.entities import MockExam, Progress
from app.services.study_plan import build_schedule_windows
from tests.conftest import login

VALID_GOAL: dict[str, Any] = {
    "current_score": 550,
    "target_score": 785,
    "duration_value": 2,
    "duration_unit": "weeks",
    "daily_minutes": 60,
    "weak_areas": ["part3", "part7", "part3"],
    "use_site_history": True,
    "notes": "平日通勤聽力 30 分鐘，週末寫模擬考。",
}


def _fake_gemini_payload(
    *,
    num_weeks: int = 2,
    listening_target: int = 400,
    reading_target: int = 385,
) -> dict[str, Any]:
    weeks = []
    for idx in range(1, num_weeks + 1):
        weeks.append(
            {
                "block_index": idx,
                "label": f"第 {idx} 週",
                "theme": f"第 {idx} 週主題：強化聽力與閱讀速度",
                "milestone": f"完成第 {idx} 週核心任務",
                "tasks": [
                    {
                        "id": f"model-random-a-{idx}",
                        "title": f"聽力 Part 3 對話練習（第 {idx} 週）",
                        "description": "完成兩組簡短對話並檢討關鍵字。",
                        "category": "listening",
                        "target_part": 3,
                        "estimated_minutes": 25,
                    },
                    {
                        "id": f"model-random-b-{idx}",
                        "title": f"閱讀 Part 7 限時訓練（第 {idx} 週）",
                        "description": "練習雙篇閱讀理解並控制時間。",
                        "category": "reading",
                        "target_part": 7,
                        "estimated_minutes": 35,
                    },
                    {
                        "id": f"model-random-c-{idx}",
                        "title": f"核心單字複習（第 {idx} 週）",
                        "description": "複習高頻商務單字。",
                        "category": "vocabulary",
                        "target_part": 4,  # intentionally invalid for vocabulary; normalized to None
                        "estimated_minutes": 20,
                    },
                ],
            }
        )
    body = {
        "overview": "這是一份為你量身規劃的兩週多益衝刺計畫。",
        "target_listening_score": listening_target,
        "target_reading_score": reading_target,
        "daily_routine": [
            {"activity": "高頻單字記憶", "minutes": 20, "tip": "善用通勤時間聽發音"},
            {"activity": "聽力與閱讀實戰", "minutes": 40, "tip": "限時完成後確實檢討"},
        ],
        "phases": [
            {
                "phase_number": 1,
                "title": "打穩核心題型",
                "week_range": "第 1–2 週",
                "goal_score": "550–785 分",
                "focus": "先補齊 Part 3 與 Part 7 弱項",
            }
        ],
        "weeks": weeks,
        "exam_tips": ["先瀏覽 Part 3/4 問題再聽音檔", "閱讀 Part 7 嚴格控制每篇時間"],
    }
    return {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"thought": True, "text": "internal reasoning ignored"},
                        {"text": json.dumps(body, ensure_ascii=False)},
                    ]
                }
            }
        ]
    }


def _override_settings(
    *,
    gemini_api_key: str | None = "test-gemini-secret-key",
    gemini_model: str = "gemini-2.5-flash",
    study_plan_limit: int = 10,
) -> Settings:
    base = get_settings()
    return base.model_copy(
        update={
            "gemini_api_key": SecretStr(gemini_api_key) if gemini_api_key else None,
            "gemini_model": gemini_model,
            "study_plan_limit": study_plan_limit,
        }
    )


def test_build_schedule_windows_caps_at_twelve_blocks() -> None:
    assert build_schedule_windows(4) == ["第 1 週", "第 2 週", "第 3 週", "第 4 週"]
    windows_24 = build_schedule_windows(24)
    assert len(windows_24) == 12
    assert windows_24[0] == "第 1–2 週"
    assert windows_24[-1] == "第 23–24 週"
    windows_52 = build_schedule_windows(52)
    assert len(windows_52) <= 12
    assert windows_52[-1].endswith("52 週")


async def test_study_plan_auth_and_csrf_required(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/v1/study-plan")).status_code == 401
    assert (await client.post("/api/v1/study-plan/generate", json=VALID_GOAL)).status_code == 401

    await login(client)
    res_no_csrf = await client.post(
        "/api/v1/study-plan/generate",
        json=VALID_GOAL,
        headers={"X-CSRF-Token": "invalid"},
    )
    assert res_no_csrf.status_code == 403


async def test_study_plan_missing_gemini_key_returns_503(client: httpx.AsyncClient) -> None:
    await login(client)
    app.dependency_overrides[get_settings] = lambda: _override_settings(gemini_api_key=None)
    try:
        status_res = await client.get("/api/v1/study-plan")
        assert status_res.status_code == 200
        assert status_res.headers["cache-control"] == "no-store"
        assert status_res.json() == {"plan": None, "gemini_configured": False}

        gen_res = await client.post("/api/v1/study-plan/generate", json=VALID_GOAL)
        assert gen_res.status_code == 503
        assert gen_res.json()["error"]["code"] == "gemini_not_configured"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "bad_payload",
    [
        {**VALID_GOAL, "target_score": 550},
        {**VALID_GOAL, "target_score": 500},
        {**VALID_GOAL, "current_score": 553},
        {**VALID_GOAL, "target_score": 782},
        {**VALID_GOAL, "duration_unit": "months", "duration_value": 13},
    ],
)
async def test_study_plan_validation_errors(
    client: httpx.AsyncClient, bad_payload: dict[str, Any]
) -> None:
    await login(client)
    app.dependency_overrides[get_settings] = lambda: _override_settings()
    try:
        res = await client.post("/api/v1/study-plan/generate", json=bad_payload)
        assert res.status_code == 422
    finally:
        app.dependency_overrides.clear()


async def test_generate_uses_header_key_site_history_and_persists_plan(
    client: httpx.AsyncClient,
) -> None:
    user_info = await login(client)
    user_id = uuid.UUID(user_info["user"]["id"])

    async with Session() as db:
        now = datetime.now(UTC)
        db.add(
            MockExam(
                user_id=user_id,
                section="listening",
                status="completed",
                question_ids=["l1"],
                answers={"l1": "A"},
                flagged_ids=[],
                played_keys=[],
                current_index=0,
                duration_seconds=2700,
                remaining_seconds=0,
                total_questions=100,
                correct_count=68,
                scaled_score=340,
                wrong_ids=[],
                part_stats=[{"part": 3, "total": 39, "correct": 20}],
                completed_at=now,
            )
        )
        db.add(
            Progress(
                user_id=user_id,
                entry_id="v1",
                category="vocabulary",
                status="review",
                attempts=2,
                correct=1,
            )
        )
        await db.commit()

    captured_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        return httpx.Response(
            200,
            json=_fake_gemini_payload(num_weeks=2, listening_target=400, reading_target=390),
        )

    app.dependency_overrides[get_settings] = lambda: _override_settings(
        gemini_api_key="my-secret-gemini-key"
    )
    app.dependency_overrides[get_gemini_transport] = lambda: httpx.MockTransport(handler)
    try:
        res = await client.post("/api/v1/study-plan/generate", json=VALID_GOAL)
        assert res.status_code == 200, res.text
        assert res.headers["cache-control"] == "no-store"
        plan = res.json()["plan"]

        assert len(captured_requests) == 1
        sent = captured_requests[0]
        assert "my-secret-gemini-key" not in str(sent.url)
        assert sent.headers["x-goog-api-key"] == "my-secret-gemini-key"
        sent_body = json.loads(sent.content.decode("utf-8"))
        instructions = sent_body["systemInstruction"]["parts"][0]["text"]
        assert "單字庫" in instructions
        assert "單字練習" not in instructions
        prompt_text = sent_body["contents"][0]["parts"][0]["text"]
        assert "340 分" in prompt_text
        assert "P3 51%" in prompt_text
        assert "待複習／重要題庫 1 筆" in prompt_text

        # Normalized score split sums to exact target_score (785)
        assert (
            plan["plan_data"]["target_listening_score"]
            + plan["plan_data"]["target_reading_score"]
            == 785
        )
        # Weak areas deduplicated
        assert plan["weak_areas"] == ["part3", "part7"]
        # Deterministic task IDs and cleaned target_part for vocabulary
        week1_tasks = plan["plan_data"]["weeks"][0]["tasks"]
        assert [t["id"] for t in week1_tasks] == ["w1-t1", "w1-t2", "w1-t3"]
        assert week1_tasks[2]["target_part"] is None
        assert plan["completed_task_ids"] == []

        # Persisted in GET
        get_res = await client.get("/api/v1/study-plan")
        assert get_res.status_code == 200
        assert get_res.json()["gemini_configured"] is True
        assert get_res.json()["plan"]["id"] == plan["id"]
    finally:
        app.dependency_overrides.clear()


async def test_tasks_tracking_isolation_regeneration_failure_safety_and_delete(
    client: httpx.AsyncClient,
) -> None:
    await login(client, "alice@example.com")
    fail_upstream = False

    def handler(_request: httpx.Request) -> httpx.Response:
        if fail_upstream:
            return httpx.Response(429, json={"error": {"message": "rate limited"}})
        return httpx.Response(200, json=_fake_gemini_payload(num_weeks=2))

    app.dependency_overrides[get_settings] = lambda: _override_settings(study_plan_limit=10)
    app.dependency_overrides[get_gemini_transport] = lambda: httpx.MockTransport(handler)
    try:
        gen1 = await client.post("/api/v1/study-plan/generate", json=VALID_GOAL)
        assert gen1.status_code == 200
        plan1_id = gen1.json()["plan"]["id"]

        # Update completed tasks (deduplicates and orders canonically)
        patch_res = await client.patch(
            "/api/v1/study-plan/tasks",
            json={"completed_task_ids": ["w2-t1", "w1-t1", "w1-t1"]},
        )
        assert patch_res.status_code == 200
        assert patch_res.json()["plan"]["completed_task_ids"] == ["w1-t1", "w2-t1"]

        # Invalid task ID rejected
        bad_patch = await client.patch(
            "/api/v1/study-plan/tasks",
            json={"completed_task_ids": ["w99-t99"]},
        )
        assert bad_patch.status_code == 422
        assert bad_patch.json()["error"]["code"] == "invalid_task_id"

        # Failed regeneration keeps previous plan and checkmarks intact
        fail_upstream = True
        failed_gen = await client.post(
            "/api/v1/study-plan/generate",
            json={**VALID_GOAL, "target_score": 860},
        )
        assert failed_gen.status_code == 503
        assert failed_gen.json()["error"]["code"] == "gemini_quota_exceeded"
        still_there = (await client.get("/api/v1/study-plan")).json()["plan"]
        assert still_there["id"] == plan1_id
        assert still_there["target_score"] == 785
        assert still_there["completed_task_ids"] == ["w1-t1", "w2-t1"]

        # Successful regeneration replaces plan and resets checkmarks
        fail_upstream = False
        gen2 = await client.post(
            "/api/v1/study-plan/generate",
            json={**VALID_GOAL, "target_score": 860},
        )
        assert gen2.status_code == 200
        assert gen2.json()["plan"]["target_score"] == 860
        assert gen2.json()["plan"]["completed_task_ids"] == []

        # Isolation: user B cannot see or delete user A's plan
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://localhost:3007",
            headers={"Origin": "http://localhost:3007"},
        ) as bob:
            await login(bob, "bob@example.com")
            assert (await bob.get("/api/v1/study-plan")).json()["plan"] is None
            assert (await bob.delete("/api/v1/study-plan")).status_code == 404

        # Alice can delete her plan
        del_res = await client.delete("/api/v1/study-plan")
        assert del_res.status_code == 204
        assert (await client.get("/api/v1/study-plan")).json()["plan"] is None
    finally:
        app.dependency_overrides.clear()


async def test_study_plan_rate_limit(client: httpx.AsyncClient) -> None:
    await login(client)
    app.dependency_overrides[get_settings] = lambda: _override_settings(study_plan_limit=1)
    app.dependency_overrides[get_gemini_transport] = lambda: httpx.MockTransport(
        lambda _req: httpx.Response(200, json=_fake_gemini_payload(num_weeks=2))
    )
    try:
        first = await client.post("/api/v1/study-plan/generate", json=VALID_GOAL)
        assert first.status_code == 200
        second = await client.post("/api/v1/study-plan/generate", json=VALID_GOAL)
        assert second.status_code == 429
        assert second.json()["error"]["code"] == "study_plan_rate_limited"
    finally:
        app.dependency_overrides.clear()
