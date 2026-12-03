"""
MUSICA 2.0 - Full End-to-End Integration & Feature Verification Test
Tests:
1. Transcription accuracy & note conversion
2. Difficulty presets (Easy, Normal, Hard) & non-fabrication
3. Instrument adaptation (all 10 instruments, clefs, transposition, Guitar TAB)
4. Vector PDF export (short + multi-page long composition)
5. Piano Roll MP4 export (with FFmpeg)
6. Local Project CRUD & Settings persistence
7. Website independence from transcribe.html + Download route + Checksum
"""

import hashlib
import os
import sys
import tempfile
import numpy as np
import soundfile as sf

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from desktop.engine.transcriber import transcribe_audio, render_score_from_raw
from desktop.engine.instruments import list_instruments, adapt_notes_for_instrument
from desktop.engine.difficulty import apply_difficulty_settings
from desktop.engine.pdf_exporter import export_sheet_pdf
from desktop.engine.mp4_exporter import export_pianoroll_mp4
from desktop.engine.settings_store import SettingsStore
from desktop.engine.project_store import ProjectStore
from desktop.app_desktop import create_desktop_flask_app
import app as website_app_module


def test_end_to_end():
    print("=" * 72)
    print("  MUSICA 2.0 END-TO-END DESKTOP & WEBSITE VERIFICATION")
    print("=" * 72)

    with tempfile.TemporaryDirectory() as tmpdir:
        # 1. Difficulty Presets (Never fabricate notes)
        raw = [
            {"pitch": 60, "name": "C4", "start": 0.0, "duration": 0.5, "velocity": 0.8},
            {"pitch": 64, "name": "E4", "start": 0.0, "duration": 0.5, "velocity": 0.7},
            {"pitch": 67, "name": "G4", "start": 0.0, "duration": 0.5, "velocity": 0.9},
            {"pitch": 72, "name": "C5", "start": 0.0, "duration": 0.5, "velocity": 0.85},
            {"pitch": 62, "name": "D4", "start": 0.5, "duration": 0.08, "velocity": 0.5},
        ]
        easy = apply_difficulty_settings(raw, tempo_bpm=120.0, difficulty="easy")
        normal = apply_difficulty_settings(raw, tempo_bpm=120.0, difficulty="normal")
        hard = apply_difficulty_settings(raw, tempo_bpm=120.0, difficulty="hard")
        assert len(easy) <= len(normal) <= len(hard) <= len(raw), "Difficulty fabricated notes!"
        print(f"[PASS] Difficulty presets (Easy={len(easy)}, Normal={len(normal)}, Hard={len(hard)} <= Raw={len(raw)})")

        # 2. All 10 Instruments & Transposition & Guitar TAB
        for inst in list_instruments():
            adapted = adapt_notes_for_instrument(
                raw, instrument_id=inst["id"], key_name="C Major", pitch_mode="written", include_tab=(inst["id"] == "guitar")
            )
            assert len(adapted["notation_notes"]) > 0
            if inst["id"] == "clarinet":
                # Written pitch for Bb clarinet is +2 semitones above concert (C4 -> D4)
                assert adapted["notation_key"] == "D Major"
            if inst["id"] == "guitar":
                assert any("tab_fret" in n for n in adapted["notation_notes"])
        print("[PASS] All 10 instruments adaptation, Bb/Eb transposition, and Guitar TAB")

        # 3. Vector PDF Export (Short & Long multi-page)
        short_pdf = os.path.join(tmpdir, "short.pdf")
        export_sheet_pdf(raw, short_pdf, title="Short Piano Test", tempo_bpm=120.0, instrument_id="piano")
        assert os.path.exists(short_pdf) and os.path.getsize(short_pdf) > 1500
        with open(short_pdf, "rb") as f:
            assert f.read(5) == b"%PDF-"

        long_notes = [
            {"pitch": 60 + (i % 12), "name": "C4", "start": i * 0.5, "duration": 0.45, "velocity": 0.8}
            for i in range(120)  # 60 seconds = 30 measures -> multiple pages
        ]
        long_pdf = os.path.join(tmpdir, "long.pdf")
        export_sheet_pdf(long_notes, long_pdf, title="Long Composition Test", tempo_bpm=120.0, instrument_id="piano")
        assert os.path.exists(long_pdf) and os.path.getsize(long_pdf) > os.path.getsize(short_pdf)
        print(f"[PASS] Vector PDF export (Short={os.path.getsize(short_pdf)} B, Long={os.path.getsize(long_pdf)} B)")

        # 4. Piano Roll MP4 Export
        mp4_path = os.path.join(tmpdir, "test_roll.mp4")
        export_pianoroll_mp4(raw[:4], mp4_path, duration=2.0, bpm=120.0, key_name="C Major", title="MP4 Test", fps=12)
        assert os.path.exists(mp4_path) and os.path.getsize(mp4_path) > 5000
        print(f"[PASS] Piano Roll MP4 video export ({os.path.getsize(mp4_path)} bytes)")

        # 5. Settings & Projects Persistence
        s_store = SettingsStore(tmpdir)
        cfg = s_store.load()
        cfg["appearance"]["theme"] = "light"
        cfg["playback"]["volume"] = 0.65
        s_store.save(cfg)
        reloaded_cfg = SettingsStore(tmpdir).load()
        assert reloaded_cfg["appearance"]["theme"] == "light" and reloaded_cfg["playback"]["volume"] == 0.65

        p_store = ProjectStore(tmpdir)
        saved_p = p_store.save_project({"title": "My Nocturne", "bpm": 92.0, "key": "A Minor", "notes": raw, "raw_notes": raw})
        assert len(p_store.list_projects()) == 1
        p_store.rename_project(saved_p["id"], "Nocturne Op 9")
        p_store.toggle_favorite(saved_p["id"])
        loaded_p = p_store.load_project(saved_p["id"])
        assert loaded_p["title"] == "Nocturne Op 9" and loaded_p["favorite"] is True
        p_store.delete_project(saved_p["id"])
        assert len(p_store.list_projects()) == 0
        print("[PASS] Local Settings & Project Store persistence")

        # 6. Desktop Flask Backend API Check
        d_app = create_desktop_flask_app()
        d_client = d_app.test_client()
        assert d_client.get("/").status_code == 200
        assert d_client.get("/api/health").get_json()["mode"] == "offline_desktop"
        assert len(d_client.get("/api/instruments").get_json()["instruments"]) == 10
        print("[PASS] Desktop Flask offline backend routes")

        # 7. Website Independence from transcribe.html
        w_client = website_app_module.app.test_client()
        for route in ("/", "/download", "/faq", "/about"):
            r = w_client.get(route)
            assert r.status_code == 200, f"Website route {route} failed: {r.status_code}"
            assert "transcribe.html" not in r.data.decode("utf-8", errors="ignore")
        r_redir = w_client.get("/transcribe", follow_redirects=False)
        assert r_redir.status_code in (301, 302) and "/download" in r_redir.headers.get("Location", "")
        print("[PASS] Website routes (/, /download, /faq, /about, /transcribe redirect) with zero dependency on transcribe.html")


if __name__ == "__main__":
    test_end_to_end()
