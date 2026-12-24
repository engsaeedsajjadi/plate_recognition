"""Recognition API tests against real PostgreSQL/Redis.

The pipeline is real code wired to deterministic fake detector/OCR models (``ai.tests.fakes``) because
the production models are not available in CI. One test runs a real Celery worker end-to-end.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import asyncpg
import cv2
import numpy as np
import pytest
from httpx import AsyncClient

from ai.pipelines import RecognitionPipeline
from ai.tests.fakes import FakeDetector, FakeOcr
from ai.types import BoundingBox, Detection, OcrResult
from app.modules.recognition import engine
from app.services.storage import LocalFileStorage, StorageError
from tests.conftest import API_DIR, TEST_DATABASE_URL, TEST_REDIS_URL
from tests.helpers import new_branch, new_member, new_tenant

pytestmark = pytest.mark.usefixtures("clean_recognition_tables")


@pytest.fixture
async def clean_recognition_tables() -> AsyncIterator[None]:
    conn = await asyncpg.connect(TEST_DATABASE_URL.replace("+asyncpg", ""))
    try:
        await conn.execute(
            "TRUNCATE recognition_reviews, recognition_results, recognition_runs, model_versions CASCADE"
        )
    finally:
        await conn.close()
    yield
    engine.set_pipeline(None)


def jpeg(width: int = 640, height: int = 360) -> bytes:
    rng = np.random.default_rng(7)
    image = rng.integers(0, 255, size=(height, width, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".jpg", image)
    assert ok
    return buf.tobytes()


def install_fake_engine(*plates: tuple[str, float, float]) -> None:
    """plates: (ocr text, detection confidence, ocr confidence)."""
    detections = [
        Detection(BoundingBox(20 + 200 * i, 50, 180 + 200 * i, 95), det)
        for i, (_, det, _) in enumerate(plates)
    ]
    ocr = [OcrResult(text, conf) for text, _, conf in plates]
    engine.set_pipeline(RecognitionPipeline(FakeDetector(detections), FakeOcr(ocr)))


@pytest.fixture
async def api(client_factory, tmp_path: Path) -> AsyncIterator[AsyncClient]:
    async with client_factory(recognition_execution="inline", storage_root=tmp_path / "storage") as client:
        client.headers.update(await new_tenant(client))
        yield client


async def upload(client: AsyncClient, data: bytes, name: str = "car.jpg", path: str = "image"):
    return await client.post(f"/api/v1/recognition/{path}", files={"file": (name, data, "image/jpeg")})


async def test_recognize_image_inline_persists_everything(api: AsyncClient) -> None:
    install_fake_engine(("۶۴د۸۷۱۱۲", 0.98, 0.97), ("12چ34567", 0.9, 0.9))
    response = await upload(api, jpeg(), name="../../etc/passwd.jpg")
    body = response.json()
    assert response.status_code == 200, body
    assert body["status"] == "completed"
    assert body["image"]["width"] == 640 and body["image"]["content_type"] == "image/jpeg"
    assert body["detector"]["name"] == "fake-detector" and body["ocr"]["name"] == "fake-ocr"
    assert set(body["timings_ms"]) == {"quality", "detection", "preprocessing", "ocr", "validation"}
    assert "image_key" not in response.text and "recognition/20" not in response.text  # no storage paths

    first, second = body["results"]
    assert first["raw_text"] == "۶۴د۸۷۱۱۲"
    assert first["normalized_text"] == "64د87112"
    assert first["display_text"] == "۶۴ د ۸۷۱ - ۱۲"
    assert first["decision"] == "auto_accept" and first["review_status"] == "none"
    assert first["validation"]["category"] == "private"
    assert first["confidence"] == pytest.approx(0.98 * 0.97, abs=1e-3)
    assert second["decision"] == "review" and second["review_status"] == "pending"
    assert second["validation"]["status"] == "unknown_letter"

    crop = await api.get(first["crop_url"])
    assert crop.status_code == 200 and crop.headers["content-type"] == "image/jpeg"
    assert cv2.imdecode(np.frombuffer(crop.content, np.uint8), cv2.IMREAD_COLOR) is not None
    original = await api.get(body["image"]["url"])
    assert original.status_code == 200 and original.content == jpeg()

    job = await api.get(f"/api/v1/recognition/jobs/{body['id']}")
    assert job.json()["results"] == body["results"]


async def test_original_filename_is_sanitised(api: AsyncClient) -> None:
    install_fake_engine()
    body = (await upload(api, jpeg(), name="..\\..\\evil\x00name.jpg")).json()
    conn = await asyncpg.connect(TEST_DATABASE_URL.replace("+asyncpg", ""))
    try:
        stored = await conn.fetchval(
            "SELECT original_filename FROM recognition_runs WHERE id = $1", uuid.UUID(body["id"])
        )
    finally:
        await conn.close()
    assert stored is not None and "/" not in stored and "\\" not in stored and not stored.startswith("..")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("../../etc/passwd", "passwd"), ("C:\\x\\car.jpg", "car.jpg"), ("a\x00b\x1f.jpg", "ab.jpg"), ("", None)],
)
def test_sanitize_filename(raw: str, expected: str | None) -> None:
    from app.modules.recognition.service import sanitize_filename

    assert sanitize_filename(raw) == expected


@pytest.mark.parametrize(
    ("data", "status", "code"),
    [
        (b"%PDF-1.7", 415, "unsupported_type"),
        (b"\xff\xd8\xff" + b"0" * 100, 422, "corrupt_image"),
        (b"", 422, "empty_file"),
    ],
)
async def test_rejects_bad_uploads(api: AsyncClient, data: bytes, status: int, code: str) -> None:
    response = await upload(api, data)
    assert response.status_code == status
    assert response.json()["error"]["code"] == code


async def test_rejects_oversized_upload(client_factory, tmp_path: Path) -> None:
    async with client_factory(
        recognition_execution="inline", storage_root=tmp_path, upload_max_bytes=2048
    ) as client:
        client.headers.update(await new_tenant(client))
        response = await upload(client, jpeg())
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"


async def test_missing_model_fails_the_run_with_a_clear_error(client_factory, tmp_path: Path) -> None:
    engine.set_pipeline(None)
    async with client_factory(
        recognition_execution="inline", storage_root=tmp_path, detector_weights=tmp_path / "missing.weights"
    ) as client:
        client.headers.update(await new_tenant(client))
        body = (await upload(client, jpeg())).json()
        status_response = await client.get("/api/v1/recognition/engine")
    assert body["status"] == "failed"
    assert body["error"]["code"] == "engine_unavailable"
    assert "missing.weights" in body["error"]["message"]
    assert body["results"] == []
    status_body = status_response.json()
    assert status_body["loaded"] is False and "missing.weights" in status_body["error"]


async def test_engine_status_reports_loaded_models(api: AsyncClient) -> None:
    install_fake_engine()
    body = (await api.get("/api/v1/recognition/engine")).json()
    assert body == {
        "execution": "inline",
        "reachable": True,
        "loaded": True,
        "error": None,
        "detector": {
            "name": "fake-detector",
            "version": "1",
            "framework": "test",
            "sha256": None,
            "details": {},
        },
        "ocr": {"name": "fake-ocr", "version": "1", "framework": "test", "sha256": None, "details": {}},
    }


async def test_jobs_endpoint_queues_then_completes(api: AsyncClient) -> None:
    install_fake_engine(("12ب34567", 0.99, 0.99))
    response = await upload(api, jpeg(), path="jobs")
    assert response.status_code == 202
    job_id = response.json()["id"]
    for _ in range(50):
        body = (await api.get(f"/api/v1/recognition/jobs/{job_id}")).json()
        if body["status"] == "completed":
            break
        await asyncio.sleep(0.05)
    assert body["status"] == "completed"
    assert body["results"][0]["normalized_text"] == "12ب34567"


async def test_search_results(api: AsyncClient) -> None:
    install_fake_engine(("12ب34567", 0.99, 0.99), ("55ج66677", 0.6, 0.6))
    await upload(api, jpeg())
    install_fake_engine(("12ب34599", 0.99, 0.99))
    await upload(api, jpeg())

    by_plate = (await api.get("/api/v1/recognition/results", params={"plate": "۱۲ب۳۴۵"})).json()
    assert by_plate["total"] == 2
    assert {r["normalized_text"] for r in by_plate["items"]} == {"12ب34567", "12ب34599"}

    reviews = (await api.get("/api/v1/recognition/results", params={"review_status": "pending"})).json()
    assert [r["normalized_text"] for r in reviews["items"]] == ["55ج66677"]

    page = (await api.get("/api/v1/recognition/results", params={"limit": 2, "offset": 2})).json()
    assert page["total"] == 3 and len(page["items"]) == 1

    bad = await api.get("/api/v1/recognition/results", params={"limit": 1000})
    assert bad.status_code == 422


async def test_review_workflow_preserves_original(api: AsyncClient) -> None:
    install_fake_engine(("12چ34567", 0.9, 0.9))
    result = (await upload(api, jpeg())).json()["results"][0]
    url = f"/api/v1/recognition/results/{result['id']}/review"

    invalid = await api.post(url, json={"action": "correct", "corrected_text": "garbage"})
    assert invalid.status_code == 422 and invalid.json()["error"]["code"] == "invalid_plate"

    missing_text = await api.post(url, json={"action": "correct"})
    assert missing_text.status_code == 422 and missing_text.json()["error"]["code"] == "validation_error"

    corrected = await api.post(
        url,
        json={
            "action": "correct",
            "corrected_text": "۱۲ ج ۳۴۵ ۶۷",
            "reason": "OCR misread letter",
        },
    )
    body = corrected.json()
    email = (await api.get("/api/v1/auth/me")).json()["email"]
    assert corrected.status_code == 200, body
    assert body["review_status"] == "corrected"
    assert body["corrected_text"] == "12ج34567" and body["final_text"] == "12ج34567"
    assert body["raw_text"] == "12چ34567" and body["normalized_text"] == "12چ34567"  # original untouched
    assert body["reviews"][0] | {"id": None, "created_at": None} == {
        "id": None,
        "created_at": None,
        "action": "correct",
        "previous_status": "pending",
        "new_status": "corrected",
        "previous_text": "12چ34567",
        "corrected_text": "12ج34567",
        "reason": "OCR misread letter",
        "reviewer": email,
    }

    found = (await api.get("/api/v1/recognition/results", params={"plate": "12ج"})).json()
    assert found["total"] == 1

    confirmed = (await api.post(url, json={"action": "confirm"})).json()
    assert confirmed["review_status"] == "confirmed"
    assert confirmed["final_text"] == "12چ34567" and confirmed["corrected_text"] is None
    assert [r["action"] for r in confirmed["reviews"]] == ["correct", "confirm"]

    detail = (await api.get(f"/api/v1/recognition/results/{result['id']}")).json()
    assert len(detail["reviews"]) == 2

    unknown = await api.post(f"/api/v1/recognition/results/{uuid.uuid4()}/review", json={"action": "reject"})
    assert unknown.status_code == 404


async def test_process_run_is_idempotent(api: AsyncClient, tmp_path: Path) -> None:
    from app.modules.recognition.service import process_run

    install_fake_engine(("12ب34567", 0.99, 0.99))
    body = (await upload(api, jpeg())).json()
    app = api._transport.app  # type: ignore[attr-defined]
    status = await process_run(
        app.state.db.sessionmaker, app.state.storage, app.state.settings, uuid.UUID(body["id"])
    )
    assert status == "completed"
    again = (await api.get(f"/api/v1/recognition/jobs/{body['id']}")).json()
    assert len(again["results"]) == 1  # not duplicated


async def test_recognition_is_isolated_between_tenants_and_needs_permission(api: AsyncClient) -> None:
    install_fake_engine(("12ب34567", 0.99, 0.99))
    body = (await upload(api, jpeg())).json()
    result = body["results"][0]
    other = await new_tenant(api)
    for url in (
        f"/api/v1/recognition/jobs/{body['id']}",
        body["image"]["url"],
        result["crop_url"],
        f"/api/v1/recognition/results/{result['id']}",
    ):
        assert (await api.get(url, headers=other)).status_code == 404, url
    review_url = f"/api/v1/recognition/results/{result['id']}/review"
    assert (await api.post(review_url, headers=other, json={"action": "reject"})).status_code == 404
    assert (await api.get("/api/v1/recognition/results", headers=other)).json()["total"] == 0

    viewer, _ = await new_member(api, dict(api.headers), "viewer")
    denied = await api.post(
        "/api/v1/recognition/image", headers=viewer, files={"file": ("a.jpg", jpeg(), "image/jpeg")}
    )
    assert denied.status_code == 403
    assert (await api.post(review_url, headers=viewer, json={"action": "reject"})).status_code == 403

    vehicle = (await api.post("/api/v1/vehicles", json={"plate": "12ب34567"})).json()
    history = (await api.get(f"/api/v1/vehicles/{vehicle['id']}/history")).json()
    assert [h["result_id"] for h in history["items"]] == [result["id"]]


async def test_branch_and_camera_are_recorded_and_checked(api: AsyncClient) -> None:
    install_fake_engine(("12ب34567", 0.99, 0.99))
    branch = await new_branch(api, dict(api.headers), "HQ")
    files = {"file": ("a.jpg", jpeg(), "image/jpeg")}
    ok = await api.post("/api/v1/recognition/image", params={"branch_id": branch}, files=files)
    assert ok.status_code == 200
    manager, _ = await new_member(api, dict(api.headers), "branch_manager", branch)
    assert (await api.get("/api/v1/recognition/results", headers=manager)).json()["total"] == 1
    foreign = await api.post(
        "/api/v1/recognition/image", params={"branch_id": str(uuid.uuid4())}, files=files
    )
    assert foreign.status_code == 404


def test_storage_rejects_unsafe_keys(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path)
    storage.put("a/b/c.jpg", b"x")
    assert storage.get("a/b/c.jpg") == b"x"
    for key in ("../escape", "/abs/path", "a/../../x", "a//b", ".hidden", ""):
        with pytest.raises(StorageError):
            storage.put(key, b"x")


async def test_worker_mode_end_to_end_with_real_celery_worker(client_factory, tmp_path: Path) -> None:
    """API dispatches to a real worker process; the worker has no model files, so the run must fail
    cleanly with engine_unavailable — proving dispatch, worker processing and DB update."""
    storage = tmp_path / "storage"
    env = {
        **os.environ,
        "ANPR_REDIS_URL": TEST_REDIS_URL,
        "ANPR_DATABASE_URL": TEST_DATABASE_URL,
        "ANPR_STORAGE_ROOT": str(storage),
        "ANPR_DETECTOR_WEIGHTS": str(tmp_path / "no-such.weights"),
        "PYTHONPATH": f"{API_DIR}{os.pathsep}{API_DIR.parents[1]}",
    }
    worker = subprocess.Popen(  # noqa: S603, ASYNC220 - fixed argv, background process, test only
        [sys.executable, "-m", "celery", "-A", "app.worker.celery_app", "worker", "--pool=solo",
         "--loglevel=WARNING", f"--hostname=rec-{uuid.uuid4().hex[:6]}@%h"],
        cwd=API_DIR, env=env, stdout=subprocess.DEVNULL, stderr=(tmp_path / "worker.log").open("w"),
    )  # fmt: skip
    try:
        async with client_factory(
            recognition_execution="worker", storage_root=storage, recognition_wait_s=30
        ) as client:
            client.headers.update(await new_tenant(client))
            response = await upload(client, jpeg())
            body = response.json()
            engine_info = await client.get("/api/v1/recognition/engine")
        log = (tmp_path / "worker.log").read_text()
        assert response.status_code == 200, (body, log)
        assert body["status"] == "failed", log
        assert body["error"]["code"] == "engine_unavailable"
        assert engine_info.json()["execution"] == "worker"
        assert engine_info.json()["reachable"] is True
        assert engine_info.json()["loaded"] is False
    finally:
        worker.terminate()
        worker.wait(timeout=15)
