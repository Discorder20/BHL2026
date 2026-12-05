from radio_agent.dashboard import page, payload, verify_audit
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
    assert data["counts"]["notes"] == 1
    assert data["counts"]["events"] == 1
    assert data["audit_integrity"]["ok"] is True
    assert verify_audit(db)[0] is True

    html = page(db, refresh_s=5)
    assert "Radio Agent — zdarzenia kryzysowe" in html
    assert "Pożar" in html
    assert '<iframe src="http://localhost:3000"' in html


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
    assert "Radio Agent" in page(tmp_path / "brak.db", refresh_s=5)
