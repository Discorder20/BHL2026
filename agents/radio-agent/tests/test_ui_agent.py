import pytest
from pydantic import ValidationError
from starlette.testclient import TestClient

from radio_agent.store import Store
from radio_agent.ui_agent import DynamicScreen, UIBlock
from radio_agent.webapp import app


def test_dynamic_screen_and_preferences_persist(tmp_path):
    store = Store(tmp_path / "radio.db")
    screen = DynamicScreen(
        headline="Spokojnie na antenie",
        mood="calm",
        rationale="Brak ważnych komunikatów.",
        blocks=[UIBlock(kind="quiet_state", title="Spokojnie")],
    )

    saved = store.save_ui_screen(screen.model_dump(mode="json"))
    prefs = store.save_ui_prefs("ruch drogowy", ["live_transcript"])

    assert store.get_ui_screen() == saved
    assert prefs["focus"] == "ruch drogowy"
    assert store.get_ui_prefs()["hidden_kinds"] == ["live_transcript"]


def test_ui_preferences_reject_unknown_blocks_and_long_focus(tmp_path):
    store = Store(tmp_path / "radio.db")

    with pytest.raises(ValueError, match="Unknown UI block"):
        store.save_ui_prefs(hidden_kinds=["custom_html"])
    with pytest.raises(ValueError, match="200 characters"):
        store.save_ui_prefs(focus="x" * 201)


def test_dynamic_screen_rejects_unknown_block_kind():
    with pytest.raises(ValidationError):
        DynamicScreen(
            headline="Niepoprawny ekran",
            mood="active",
            rationale="",
            blocks=[{"kind": "raw_html", "body": "<script>alert(1)</script>"}],
        )


def test_radio_feed_serves_dynamic_ui_state(tmp_path, monkeypatch):
    database = tmp_path / "radio.db"
    store = Store(database)
    screen = store.save_ui_screen(
        DynamicScreen(
            headline="Utrudnienia w ruchu",
            mood="active",
            rationale="Zapisano ważną informację drogową.",
            blocks=[UIBlock(kind="summary_brief", body="Zamknięta droga.")],
        ).model_dump(mode="json")
    )
    store.save_ui_prefs("ruch drogowy", ["live_transcript"])
    store.add_segment("Zamknięta droga")
    monkeypatch.setenv("RADIO_DB", str(database))

    with TestClient(app) as client:
        response = client.get("/radio/feed")

    assert response.status_code == 200
    data = response.json()
    assert data["ui_screen"] == screen
    assert data["ui_prefs"]["focus"] == "ruch drogowy"
    assert data["segments"][0]["text"] == "Zamknięta droga"


def test_radio_media_supports_byte_ranges(tmp_path, monkeypatch):
    import radio_agent.webapp as webapp

    database = tmp_path / "radio.db"
    Store(database)
    recording = tmp_path / "recording.mp3"
    recording.write_bytes(b"0123456789")
    monkeypatch.setenv("RADIO_DB", str(database))
    monkeypatch.setattr(webapp, "_media_file", lambda _: recording)

    with TestClient(app) as client:
        partial = client.get("/radio/media", headers={"Range": "bytes=2-5"})
        invalid = client.get("/radio/media", headers={"Range": "bytes=99-"})

    assert partial.status_code == 206
    assert partial.content == b"2345"
    assert partial.headers["content-range"] == "bytes 2-5/10"
    assert invalid.status_code == 416
