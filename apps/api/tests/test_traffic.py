"""Access control, parking, alerts, reports, edge ingestion and the live camera path (real PostgreSQL)."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import cv2
import numpy as np
import pytest
from httpx import AsyncClient

from ai.pipelines import RecognitionPipeline
from ai.tests.fakes import FakeDetector, FakeOcr
from ai.types import BoundingBox, Detection, OcrResult
from app.camera.simulate import simulate
from app.camera.source import CaptureSource, probe
from app.modules.recognition import engine as recognition_engine
from app.modules.traffic.engine import Rule, decide_access, parking_fee
from tests.conftest import make_settings
from tests.helpers import V1, new_branch, new_member, new_tenant

PLATE = "12ب34567"
MONDAY_NOON = datetime(2026, 12, 21, 12, 0)


def rule(effect: str = "allow", **values) -> Rule:
    return Rule(uuid.uuid4(), effect, **values)


def decide(*rules: Rule, status: str | None = "active", certain: bool = True, local: datetime = MONDAY_NOON):
    return decide_access(plates={PLATE}, vehicle_status=status, certain=certain, rules=rules, local=local)


def test_access_is_denied_by_default() -> None:
    assert decide().outcome == "deny"


def test_general_rule_covers_only_registered_vehicles() -> None:
    assert decide(rule()).outcome == "allow"
    assert decide(rule(), status=None).outcome == "deny"
    assert decide(rule(plate=PLATE), status=None).outcome == "allow"


def test_blocked_and_inactive_vehicles_never_pass() -> None:
    assert decide(rule(plate=PLATE, priority=1000), status="blocked").reason == "vehicle_blocked"
    assert decide(rule(), status="inactive").outcome == "deny"


def test_uncertain_reading_is_never_allowed_automatically() -> None:
    assert decide(rule(), certain=False).outcome == "manual"


def test_deny_wins_ties_and_priority_wins_over_effect() -> None:
    assert decide(rule(), rule("deny")).outcome == "deny"
    assert decide(rule(priority=5), rule("deny")).outcome == "allow"


@pytest.mark.parametrize(
    ("values", "local", "outcome"),
    [
        ({"valid_until": date(2026, 12, 20)}, MONDAY_NOON, "deny"),
        ({"valid_from": date(2026, 12, 21)}, MONDAY_NOON, "allow"),
        ({"start_time": time(8), "end_time": time(11)}, MONDAY_NOON, "deny"),
        ({"weekdays": "0"}, MONDAY_NOON, "allow"),
        ({"weekdays": "12"}, MONDAY_NOON, "deny"),
        # Monday night shift continues into Tuesday morning
        ({"start_time": time(22), "end_time": time(6), "weekdays": "0"}, datetime(2026, 12, 22, 5), "allow"),
        ({"start_time": time(22), "end_time": time(6), "weekdays": "0"}, datetime(2026, 12, 21, 5), "deny"),
        ({"start_time": time(22), "end_time": time(6)}, MONDAY_NOON, "deny"),
    ],
)
def test_rule_schedule(values, local, outcome) -> None:
    assert decide(rule(**values), local=local).outcome == outcome


@pytest.mark.parametrize(
    ("minutes", "fee"),
    [(15, 0), (16, 100), (75, 100), (76, 200), (15 + 60 * 24, 500), (15 + 60 * 25, 600)],
)
def test_parking_fee(minutes, fee) -> None:
    assert parking_fee(minutes, free_minutes=15, hourly_rate=100, daily_max=500) == fee


# --- API --------------------------------------------------------------------------------------------


@pytest.fixture
async def site(client_factory, tmp_path: Path) -> AsyncIterator[tuple[AsyncClient, dict, str]]:
    async with client_factory(storage_root=tmp_path / "storage", event_dedupe_s=0) as client:
        admin = await new_tenant(client)
        yield client, admin, await new_branch(client, admin, "Main")


async def post(client, headers, path, expect=201, **body):
    response = await client.post(f"{V1}{path}", headers=headers, json=body)
    assert response.status_code == expect, response.text
    return response.json()


async def get(client, headers, path):
    response = await client.get(f"{V1}{path}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


async def test_access_parking_and_reports(site) -> None:
    client, admin, branch = site
    await post(client, admin, "/vehicles", plate=PLATE, owner_name="=cmd()")
    await post(client, admin, "/access/rules", name="residents", effect="allow")
    facility = await post(
        client, admin, "/parking/facilities", branch_id=branch, name="P1", capacity=10, hourly_rate=100
    )

    entry = await post(client, admin, "/events", plate=PLATE, direction="in", branch_id=branch)
    assert entry["outcome"] == "allow"
    assert (await get(client, admin, "/parking/occupancy"))[0]["occupied"] == 1

    # a second entry without an exit raises an alert and does not open a second session
    await post(client, admin, "/events", plate=PLATE, direction="in", branch_id=branch)
    sessions = await get(client, admin, "/parking/sessions?status=open")
    assert sessions["total"] == 1

    await post(client, admin, "/events", plate=PLATE, direction="out", branch_id=branch)
    closed = await get(client, admin, "/parking/sessions?status=closed")
    assert closed["total"] == 1 and closed["items"][0]["fee"] == 100
    assert closed["items"][0]["facility_id"] == facility["id"]

    stranger = await post(client, admin, "/events", plate="98ج76543", direction="in", branch_id=branch)
    assert stranger["outcome"] == "deny"
    assert (await get(client, admin, "/parking/occupancy"))[0]["occupied"] == 0

    alerts = await get(client, admin, "/alerts?open_only=true")
    assert [a["kind"] for a in alerts["items"]] == ["missing_exit"]
    ack = await client.patch(f"{V1}/alerts/{alerts['items'][0]['id']}", headers=admin)
    assert ack.json()["acknowledged_at"]

    override = await post(
        client, admin, "/access/decisions", event_id=stranger["id"], outcome="allow", reason="guest of 12"
    )
    assert override["decided_by"]
    events = await get(client, admin, "/events?plate=98")
    assert events["items"][0]["outcome"] == "allow"

    overview = await get(client, admin, "/analytics/overview")
    assert overview["passages_today"] == 4 and overview["registered_vehicles"] == 1

    report = await client.get(f"{V1}/reports/traffic", headers=admin)
    assert report.headers["content-type"].startswith("text/csv")
    assert report.text.count("\n") == 5 and PLATE in report.text
    assert (await client.get(f"{V1}/reports/parking", headers=admin)).text.count("\n") == 2


async def test_rules_can_be_edited_checked_and_blocking_alerts(site) -> None:
    client, admin, branch = site
    vehicle = await post(client, admin, "/vehicles", plate=PLATE)
    made = await post(client, admin, "/access/rules", name="residents", effect="allow")
    assert (await post(client, admin, "/access/check", 200, plate=PLATE))["outcome"] == "allow"

    patched = await client.patch(f"{V1}/access/rules/{made['id']}", headers=admin, json={"is_active": False})
    assert patched.status_code == 200, patched.text
    assert (await post(client, admin, "/access/check", 200, plate=PLATE))["reason"] == "no_matching_rule"

    await client.patch(f"{V1}/vehicles/{vehicle['id']}", headers=admin, json={"status": "blocked"})
    event = await post(client, admin, "/events", plate=PLATE, direction="in", branch_id=branch)
    assert event["reason"] == "vehicle_blocked"
    assert (await get(client, admin, "/alerts"))["items"][0]["severity"] == "critical"
    assert (await client.delete(f"{V1}/access/rules/{made['id']}", headers=admin)).status_code == 204


async def test_tenants_and_roles_are_enforced(site) -> None:
    client, admin, branch = site
    made = await post(client, admin, "/access/rules", name="r", effect="deny")
    event = await post(client, admin, "/events", plate=PLATE, direction="in", branch_id=branch)
    other = await new_tenant(client)
    assert (await get(client, other, "/events"))["total"] == 0
    assert (await get(client, other, "/access/rules")) == []
    assert (await client.delete(f"{V1}/access/rules/{made['id']}", headers=other)).status_code == 404
    await post(client, other, "/access/decisions", 404, event_id=event["id"], outcome="allow", reason="abc")
    await post(client, other, "/events", 404, plate=PLATE, direction="in", branch_id=branch)

    viewer, _ = await new_member(client, admin, "viewer")
    await post(client, viewer, "/access/rules", 403, name="x", effect="allow")
    await post(client, viewer, "/events", 403, plate=PLATE, direction="in")


async def test_edge_events_need_a_key_and_are_idempotent(site) -> None:
    client, admin, branch = site
    key = await post(client, admin, "/api-keys", branch_id=branch, name="gate")
    body = {
        "source_event_id": uuid.uuid4().hex,
        "plate": PLATE,
        "direction": "in",
        "confidence": 0.9,
        "certain": True,
        "occurred_at": (datetime.now(UTC) - timedelta(hours=1)).isoformat(),
    }
    await post(client, {}, "/edge/events", 401, **body)
    await post(client, {"X-API-Key": "anpr_wrong"}, "/edge/events", 401, **body)
    device = {"X-API-Key": key["key"]}
    first = await post(client, device, "/edge/events", 200, **body)
    again = await post(client, device, "/edge/events", 200, **body)
    assert first["duplicate"] is False and again["duplicate"] is True
    assert again["event_id"] == first["event_id"]
    # the key opens nothing else
    assert (await client.get(f"{V1}/events", headers=device)).status_code == 401
    listed = await get(client, admin, "/api-keys")
    assert "key" not in listed[0] and listed[0]["last_used_at"]
    assert (await client.delete(f"{V1}/api-keys/{key['id']}", headers=admin)).status_code == 204
    await post(client, device, "/edge/events", 401, **body)


def make_video(path: Path, frames: int = 75) -> Path:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 25, (320, 240))
    assert writer.isOpened()
    for i in range(frames):
        writer.write(np.full((240, 320, 3), i % 255, dtype=np.uint8))
    writer.release()
    return path


def test_video_source_reads_and_probes(tmp_path: Path) -> None:
    video = str(make_video(tmp_path / "v.avi"))
    assert probe(video) == (320, 240)
    assert probe(str(tmp_path / "missing.avi")) is None
    source = CaptureSource(video)
    seconds = []
    while got := source.read(0.5):
        seconds.append(got[1])
    source.close()
    assert len(seconds) >= 5 and seconds == sorted(seconds)


async def test_simulated_camera_records_one_passage_with_evidence(site, tmp_path: Path) -> None:
    client, admin, branch = site
    camera = await post(client, admin, "/cameras", branch_id=branch, name="gate", direction="in")
    await post(client, admin, "/vehicles", plate=PLATE)
    await post(client, admin, "/access/rules", name="residents", effect="allow")
    recognition_engine.set_pipeline(
        RecognitionPipeline(
            FakeDetector([Detection(BoundingBox(20, 50, 180, 95), 0.99)]), FakeOcr([OcrResult(PLATE, 0.99)])
        )
    )
    try:
        settings = make_settings(storage_root=tmp_path / "storage", camera_interval_s=0.2)
        assert await simulate(settings, uuid.UUID(camera["id"]), str(make_video(tmp_path / "v.avi"))) == 1
    finally:
        recognition_engine.set_pipeline(None)

    events = await get(client, admin, "/events")
    assert events["total"] == 1
    event = events["items"][0]
    assert (event["plate"], event["direction"], event["source"]) == (PLATE, "in", "camera")
    assert event["certain"] is True and event["outcome"] == "allow"
    result = await get(client, admin, f"/recognition/results/{event['result_id']}")
    assert result["normalized_text"] == PLATE
