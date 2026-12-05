from radio_agent.dashboard import _media_file, page, payload, verify_audit
from radio_agent.store import Store


def test_dashboard_payload_and_audit(tmp_path):
    db = tmp_path / "radio.db"
    store = Store(db)
    store.add_segment("Pożar fabryki")
    store.add_digest("Podsumowanie pożaru")
    store.add_notes(
        [
            {
                "title": "Pożar",
                "detail": "Ewakuacja mieszkańców",
                "importance": 5,
                "category": "ostrzeżenie",
            }
        ]
    )
    store.upsert_event(
        {
            "event_type": "pożar",
            "location": "Charnowo",
            "urgency": 5,
            "description": "Pożar fabryki",
            "evidence": "Pożar fabryki",
            "casualties": None,
            "verified": 1,
            "segment_ids": [1],
        }
    )
    store.add_audit("capture", "test")

    data = payload(db)
    assert data["counts"]["segments"] == 1
    assert data["counts"]["digests"] == 1
    assert data["last_summary"] == "Podsumowanie pożaru"
    assert data["counts"]["notes"] == 1
    assert data["counts"]["events"] == 1
    assert data["audit_integrity"]["ok"] is True
    assert verify_audit(db)[0] is True

    html = page(db, refresh_s=5)
    assert "Radio Agent" in html
    assert "Pożar" in html
    assert '<iframe src="http://localhost:3000"' in html
    assert "Transkrypcja na żywo" in html
    assert 'id="radio-audio"' in html
    assert 'class="visualizer"' in html
    assert "#080d12" in html
    assert "refreshDashboard" in html


def test_dashboard_missing_database_is_safe(tmp_path):
    data = payload(tmp_path / "brak.db")
    assert data["counts"] == {
        "segments": 0,
        "digests": 0,
        "notes": 0,
        "events": 0,
        "event_reports": 0,
        "audit": 0,
    }
    assert data["last_summary"] is None
    assert "Radio Agent" in page(tmp_path / "brak.db", refresh_s=5)


def test_dashboard_only_serves_audio_from_recordings_directory(tmp_path):
    db = tmp_path / "radio.db"
    store = Store(db)
    recording_dir = tmp_path / "recordings"
    recording_dir.mkdir()
    mp3 = recording_dir / "demo.mp3"
    mp3.write_bytes(b"mp3 bytes")
    store.add_audit("capture", str(mp3))

    assert _media_file(db, recording_dir) == mp3
    outside = tmp_path / "outside.mp3"
    outside.write_bytes(b"not served")
    other_db = tmp_path / "other.db"
    Store(other_db).add_audit("capture", str(outside))
    assert _media_file(other_db, recording_dir) is None


def test_dashboard_shows_completed_mp3_on_initial_render(tmp_path):
    db = tmp_path / "radio.db"
    store = Store(db)
    store.add_audit("capture", "demo.mp3", decision="EOF")
    store.add_audit("speak", decision="summary saved")

    data = payload(db)
    assert data["progress"]["complete"] is True
    html = page(db, refresh_s=5)
    assert "Przetwarzanie MP3 zakończone" in html
    assert 'class="dot done"' in html


def test_dashboard_keeps_graph_active_after_eof_until_processing_finishes(tmp_path):
    db = tmp_path / "radio.db"
    store = Store(db)
    store.add_audit("capture", "demo.mp3", decision="koniec źródła (EOF)")
    store.add_audit("save_events", decision="zdarzenia zapisane")

    data = payload(db)

    assert data["progress"]["active"] is True
    assert data["progress"]["complete"] is False
    assert data["progress"]["node"] == "save_events"


def test_dashboard_does_not_treat_acp_stub_command_as_radio_graph_work(tmp_path):
    db = tmp_path / "radio.db"
    Store(db).add_audit(
        "acp.command",
        "/start",
        decision="[stub] nasłuch nie jest uruchamiany w trybie diagnostycznym.",
    )

    data = payload(db)

    assert data["progress"]["active"] is False
    assert data["progress"]["node"] is None
    assert (
        data["progress"]["stage"]
        == "Nasłuch nie został uruchomiony (tryb diagnostyczny)"
    )
