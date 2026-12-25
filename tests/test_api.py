"""
The HTTP API, end to end, with a script as the model.

These need the full requirements (FastAPI, Gradio, the OpenAI client). With
only the replay engine installed they are skipped, and the rest still runs.
"""

import os
from datetime import datetime, timedelta

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("gradio")
pytest.importorskip("openai")

from fastapi.testclient import TestClient   # noqa: E402

from clinic import world   # noqa: E402
from evals.stand_in import ScriptedClient   # noqa: E402

from helpers import CONFIRM, book, say   # noqa: E402


@pytest.fixture(scope="module")
def api():
    # api.py builds its model client at import and stops without these. The
    # values are placeholders: every test swaps the client for a script.
    os.environ.setdefault("MODEL_BASE_URL", "http://model.invalid/v1")
    os.environ.setdefault("MODEL_API_KEY", "not-a-key")
    os.environ.setdefault("MODEL_NAME", "scripted")
    # Gradio phones home when it is imported. A test run should not.
    os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    import api
    return api


def a_weekday_at_ten():
    """A slot the guards allow whenever the test runs: a weekday, 10:00, at least two days ahead."""
    day = datetime.now() + timedelta(days=2)
    while day.weekday() > 4:
        day += timedelta(days=1)
    return day.strftime("%Y-%m-%dT10:00")


def test_a_booking_over_http_leaves_a_trace_that_replays(api, monkeypatch, tmp_path):
    start = a_weekday_at_ten()
    monkeypatch.setattr(api, "client", ScriptedClient([book(start), say("Shall I book it?"), CONFIRM, say("Booked.")]))
    monkeypatch.setattr(api, "TRACES_DIR", tmp_path / "traces")
    world_before = list(world.BOOKED)
    http = TestClient(api.app)

    session_id = http.post("/sessions").json()["session_id"]
    proposal = http.post(f"/sessions/{session_id}/messages", json={"text": "that slot, please"}).json()
    booking = http.post(f"/sessions/{session_id}/messages", json={"text": "yes"}).json()

    assert proposal == {"reply": "Shall I book it?", "booked": world_before}   # proposed, not booked
    assert booking == {"reply": "Booked.", "booked": world_before + [start]}
    assert world.BOOKED == world_before   # the session booked into its own copy

    trace = http.get(f"/sessions/{session_id}/trace").json()
    assert trace["run_id"] == session_id and len(trace["steps"]) == 14

    verdicts = http.post(f"/sessions/{session_id}/verify").json()
    assert not [v for v in verdicts if v["status"] in ("divergence", "inconsistent", "missing_step")]
    assert [v["status"] for v in verdicts if v["name"] == "confirmation_flow"] == ["match"]

    # the trace outlives the server: it is on disk after every turn
    assert (tmp_path / "traces" / f"{session_id}.json").is_file()


def test_a_yes_from_a_second_client_books_the_slot_the_first_client_was_offered(api, monkeypatch, tmp_path):
    # the limit the README states: a message carries only its text, so the API
    # cannot tell the patient from a stranger who knows the session_id
    start = a_weekday_at_ten()
    monkeypatch.setattr(api, "client", ScriptedClient([book(start), say("Shall I book it?"), CONFIRM, say("Booked.")]))
    monkeypatch.setattr(api, "TRACES_DIR", tmp_path / "traces")
    patient, stranger = TestClient(api.app), TestClient(api.app)

    session_id = patient.post("/sessions").json()["session_id"]
    patient.post(f"/sessions/{session_id}/messages", json={"text": "that slot, please"})
    booking = stranger.post(f"/sessions/{session_id}/messages", json={"text": "yes"}).json()

    assert start in booking["booked"]
    verdicts = stranger.post(f"/sessions/{session_id}/verify").json()
    assert not [v for v in verdicts if v["status"] in ("divergence", "inconsistent", "missing_step")]


def test_a_turn_that_fails_still_leaves_its_steps_on_disk(api, monkeypatch, tmp_path):
    monkeypatch.setattr(api, "client", ScriptedClient([]))   # the model call raises at once
    monkeypatch.setattr(api, "TRACES_DIR", tmp_path / "traces")
    http = TestClient(api.app, raise_server_exceptions=False)

    session_id = http.post("/sessions").json()["session_id"]
    response = http.post(f"/sessions/{session_id}/messages", json={"text": "hello"})

    assert response.status_code == 500
    saved = (tmp_path / "traces" / f"{session_id}.json").read_text()
    assert '"user_message"' in saved   # what was recorded before the failure


def test_a_session_that_does_not_exist_is_a_404(api):
    http = TestClient(api.app)

    assert http.post("/sessions/nope/messages", json={"text": "hi"}).status_code == 404
    assert http.get("/sessions/nope/trace").status_code == 404
