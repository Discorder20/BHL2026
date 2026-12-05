from radio_agent import webapp


def test_radio_sources_are_limited_to_local_recordings(tmp_path, monkeypatch):
    recordings = tmp_path / "recordings"
    recordings.mkdir()
    demo = recordings / "demo.mp3"
    demo.write_bytes(b"audio")
    (recordings / "notes.txt").write_text("not audio")
    outside = tmp_path / "outside.mp3"
    outside.write_bytes(b"outside")
    (recordings / "linked.mp3").symlink_to(outside)
    monkeypatch.setattr(webapp, "_recordings_dir", lambda: recordings)

    assert webapp._available_recordings() == [
        {"name": "demo.mp3", "label": "demo"}
    ]
    assert webapp._resolve_recording("demo.mp3") == demo
    assert webapp._resolve_recording("../outside.mp3") is None
    assert webapp._resolve_recording("linked.mp3") is None
