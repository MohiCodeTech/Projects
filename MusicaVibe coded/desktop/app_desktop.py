"""
MUSICA 2.0 - Standalone Windows Desktop Application
Runs an offline-first PyWebView native window backed by a 127.0.0.1-only Flask engine.
Zero audio or personal data ever leaves the user's computer.
"""

import gc
import datetime
import os
import shutil
import socket
import sys
import threading
import time
import uuid
import webbrowser

from flask import Flask, jsonify, render_template, request, send_file, send_from_directory
from werkzeug.serving import make_server
from werkzeug.utils import secure_filename

# Ensure package root is importable both in dev mode and PyInstaller frozen bundle
if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    BUNDLE_ROOT = sys._MEIPASS
    DESKTOP_DIR = os.path.join(BUNDLE_ROOT, "desktop")
else:
    DESKTOP_DIR = os.path.dirname(os.path.abspath(__file__))
    BUNDLE_ROOT = os.path.dirname(DESKTOP_DIR)

if BUNDLE_ROOT not in sys.path:
    sys.path.insert(0, BUNDLE_ROOT)

from desktop import __version__
from desktop.engine.instruments import list_instruments
from desktop.engine.midi_writer import create_midi_file
from desktop.engine.mp4_exporter import export_pianoroll_mp4
from desktop.engine.musicxml_writer import create_musicxml
from desktop.engine.pdf_exporter import export_sheet_pdf
from desktop.engine.project_store import ProjectStore
from desktop.engine.settings_store import SettingsStore, get_app_data_dir
from desktop.engine.transcriber import (
    TranscriptionCancelledError,
    render_score_from_raw,
    transcribe_audio,
)

ALLOWED_EXTENSIONS = {"wav", "mp3", "ogg", "flac", "m4a", "aac", "aiff", "aif", "wma"}

DATA_DIR = get_app_data_dir()
CACHE_DIR = os.path.join(DATA_DIR, "workspace_cache")
os.makedirs(CACHE_DIR, exist_ok=True)

SAMPLES_DIR = os.path.join(DESKTOP_DIR, "static", "samples")
TEMPLATES_DIR = os.path.join(DESKTOP_DIR, "templates")
STATIC_DIR = os.path.join(DESKTOP_DIR, "static")
ICON_PATH = os.path.join(DESKTOP_DIR, "assets", "musica.ico")

settings_store = SettingsStore(DATA_DIR)
project_store = ProjectStore(DATA_DIR)

# Active transcription jobs (thread-safe)
JOBS = {}
JOBS_LOCK = threading.Lock()


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def create_desktop_flask_app():
    app = Flask(
        "musica_desktop",
        template_folder=TEMPLATES_DIR,
        static_folder=STATIC_DIR,
        static_url_path="/static",
    )
    app.config["MAX_CONTENT_LENGTH"] = 250 * 1024 * 1024  # 250 MB local audio files
    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0

    @app.route("/")
    def index():
        return render_template("desktop.html", app_version=__version__)

    @app.route("/api/health")
    def health():
        return jsonify({
            "status": "ok",
            "version": __version__,
            "mode": "offline_desktop",
            "host": "127.0.0.1",
            "data_dir": DATA_DIR,
        })

    @app.route("/api/instruments")
    def api_instruments():
        return jsonify({"instruments": list_instruments()})

    @app.route("/api/settings", methods=["GET", "POST"])
    def api_settings():
        if request.method == "GET":
            return jsonify(settings_store.load())
        payload = request.get_json(silent=True) or {}
        saved = settings_store.save(payload)
        return jsonify(saved)

    @app.route("/api/settings/reset", methods=["POST"])
    def api_settings_reset():
        return jsonify(settings_store.reset())

    @app.route("/api/projects", methods=["GET"])
    def api_projects_list():
        return jsonify({"projects": project_store.list_projects()})

    @app.route("/api/projects/save", methods=["POST"])
    def api_projects_save():
        payload = request.get_json(silent=True) or {}
        audio_file = payload.get("audio_file")
        audio_src = None
        if audio_file:
            cand = os.path.join(CACHE_DIR, secure_filename(os.path.basename(audio_file)))
            if os.path.exists(cand):
                audio_src = cand
            elif payload.get("id"):
                existing = project_store.load_project(payload["id"])
                if existing and existing.get("audio_path") and os.path.exists(existing["audio_path"]):
                    audio_src = existing["audio_path"]
        record = project_store.save_project(payload, audio_src_path=audio_src)
        return jsonify({"status": "saved", "project": record})

    @app.route("/api/projects/<project_id>", methods=["GET", "DELETE"])
    def api_project_detail(project_id):
        if request.method == "DELETE":
            ok = project_store.delete_project(project_id)
            return jsonify({"deleted": ok})
        proj = project_store.load_project(project_id)
        if not proj:
            return jsonify({"error": "Project not found"}), 404
        # Prepare playable cache URL & downloadable temp files for opened project
        audio_url = ""
        if proj.get("audio_path") and os.path.exists(proj["audio_path"]):
            cache_name = f"{proj['id']}_{os.path.basename(proj['audio_path'])}"
            cache_dest = os.path.join(CACHE_DIR, cache_name)
            if not os.path.exists(cache_dest):
                shutil.copy2(proj["audio_path"], cache_dest)
            audio_url = f"/cache/{cache_name}"
        proj["audio_url"] = audio_url
        return jsonify(proj)

    @app.route("/api/projects/<project_id>/rename", methods=["POST"])
    def api_project_rename(project_id):
        data = request.get_json(silent=True) or {}
        rec = project_store.rename_project(project_id, data.get("title"), data.get("folder_tag"))
        if not rec:
            return jsonify({"error": "Project not found"}), 404
        return jsonify({"status": "renamed", "project": rec})

    @app.route("/api/projects/<project_id>/favorite", methods=["POST"])
    def api_project_favorite(project_id):
        rec = project_store.toggle_favorite(project_id)
        if not rec:
            return jsonify({"error": "Project not found"}), 404
        return jsonify({"status": "updated", "favorite": rec["favorite"]})

    def _launch_transcription_job(audio_path, display_title, params):
        job_id = uuid.uuid4().hex[:12]
        cancel_event = threading.Event()
        with JOBS_LOCK:
            JOBS[job_id] = {
                "job_id": job_id,
                "status": "running",
                "stage": "loading",
                "stage_label": "Loading audio",
                "detail": "Preparing local audio pipeline...",
                "progress": 0.05,
                "started_at": time.perf_counter(),
                "elapsed": 0.0,
                "cancel_event": cancel_event,
                "result": None,
                "error": None,
            }

        def progress_cb(stage, label, detail, ratio):
            with JOBS_LOCK:
                if job_id in JOBS:
                    JOBS[job_id]["stage"] = stage
                    JOBS[job_id]["stage_label"] = label
                    JOBS[job_id]["detail"] = detail
                    JOBS[job_id]["progress"] = float(ratio)
                    JOBS[job_id]["elapsed"] = round(time.perf_counter() - JOBS[job_id]["started_at"], 2)

        def worker():
            try:
                res = transcribe_audio(
                    audio_path=audio_path,
                    output_dir=CACHE_DIR,
                    mode=params.get("mode", "polyphonic"),
                    difficulty=params.get("difficulty", "normal"),
                    instrument_id=params.get("instrument_id", "piano"),
                    pitch_mode=params.get("pitch_mode", "written"),
                    include_tab=bool(params.get("include_tab", False)),
                    sensitivity=float(params.get("sensitivity", 0.55)),
                    note_density=params.get("note_density"),
                    rhythmic_grid=params.get("rhythmic_grid"),
                    simplification_strength=params.get("simplification_strength"),
                    title=display_title,
                    progress_callback=progress_cb,
                    cancel_event=cancel_event,
                )
                res["title"] = display_title
                res["audio_url"] = f"/cache/{res['audio_file']}"
                res["midi_url"] = f"/api/download/midi/{res['midi_file']}"
                res["musicxml_url"] = f"/api/download/musicxml/{res['musicxml_file']}"

                # Auto-save project if enabled in settings
                cfg = settings_store.load()
                if cfg.get("general", {}).get("auto_save_projects", True):
                    saved = project_store.save_project(res, audio_src_path=audio_path)
                    res["project_id"] = saved["id"]

                with JOBS_LOCK:
                    if job_id in JOBS:
                        JOBS[job_id]["status"] = "completed"
                        JOBS[job_id]["stage"] = "done"
                        JOBS[job_id]["stage_label"] = "Finalizing transcription"
                        JOBS[job_id]["progress"] = 1.0
                        JOBS[job_id]["elapsed"] = round(time.perf_counter() - JOBS[job_id]["started_at"], 2)
                        JOBS[job_id]["result"] = res
            except TranscriptionCancelledError:
                with JOBS_LOCK:
                    if job_id in JOBS:
                        JOBS[job_id]["status"] = "cancelled"
                        JOBS[job_id]["stage_label"] = "Cancelled"
                        JOBS[job_id]["detail"] = "Transcription cancelled safely."
            except Exception as exc:
                with JOBS_LOCK:
                    if job_id in JOBS:
                        JOBS[job_id]["status"] = "error"
                        JOBS[job_id]["error"] = str(exc)
            finally:
                gc.collect()

        t = threading.Thread(target=worker, daemon=True)
        t.start()
        return job_id

    @app.route("/api/jobs/start", methods=["POST"])
    def api_job_start():
        if "audio" not in request.files:
            return jsonify({"error": "No audio file provided."}), 400
        file = request.files["audio"]
        if not file.filename or not allowed_file(file.filename):
            return jsonify({"error": f"Unsupported file format. Supported: {', '.join(sorted(ALLOWED_EXTENSIONS))}"}), 400

        safe_name = secure_filename(file.filename)
        unique_id = uuid.uuid4().hex[:8]
        save_name = f"{unique_id}_{safe_name}"
        save_path = os.path.join(CACHE_DIR, save_name)
        file.save(save_path)

        params = {
            "mode": request.form.get("mode", "polyphonic"),
            "difficulty": request.form.get("difficulty", "normal"),
            "instrument_id": request.form.get("instrument_id", "piano"),
            "pitch_mode": request.form.get("pitch_mode", "written"),
            "include_tab": request.form.get("include_tab", "false").lower() == "true",
            "sensitivity": float(request.form.get("sensitivity", 0.55)),
        }
        for k in ("note_density", "simplification_strength"):
            if request.form.get(k) not in (None, "", "null"):
                params[k] = float(request.form.get(k))
        if request.form.get("rhythmic_grid"):
            params["rhythmic_grid"] = request.form.get("rhythmic_grid")

        title = os.path.splitext(file.filename)[0]
        job_id = _launch_transcription_job(save_path, title, params)
        return jsonify({"job_id": job_id})

    @app.route("/api/jobs/start-sample", methods=["POST"])
    def api_job_start_sample():
        data = request.get_json(silent=True) or {}
        sample_name = data.get("sample", "sample_classical_fur_elise.wav")
        sample_path = os.path.join(SAMPLES_DIR, os.path.basename(sample_name))
        if not os.path.exists(sample_path):
            return jsonify({"error": f"Sample not found: {sample_name}"}), 404

        dest_name = f"sample_{uuid.uuid4().hex[:8]}_{os.path.basename(sample_name)}"
        dest_path = os.path.join(CACHE_DIR, dest_name)
        shutil.copy2(sample_path, dest_path)

        pretty_names = {
            "sample_classical_fur_elise.wav": "Fur Elise Motif (Classical Piano)",
            "sample_lofi_chords.wav": "Lo-Fi Pop Chords (C - G - Am - F)",
            "sample_jazz_blues.wav": "Jazz Blues Hook",
        }
        title = pretty_names.get(sample_name, os.path.splitext(sample_name)[0])
        job_id = _launch_transcription_job(dest_path, title, data)
        return jsonify({"job_id": job_id})

    @app.route("/api/jobs/start-local-path", methods=["POST"])
    def api_job_start_local_path():
        data = request.get_json(silent=True) or {}
        src_path = data.get("file_path", "")
        if not src_path or not os.path.isfile(src_path) or not allowed_file(src_path):
            return jsonify({"error": "Invalid or unsupported local audio file."}), 400
        dest_name = f"{uuid.uuid4().hex[:8]}_{secure_filename(os.path.basename(src_path))}"
        dest_path = os.path.join(CACHE_DIR, dest_name)
        shutil.copy2(src_path, dest_path)
        title = os.path.splitext(os.path.basename(src_path))[0]
        job_id = _launch_transcription_job(dest_path, title, data)
        return jsonify({"job_id": job_id})

    @app.route("/api/jobs/<job_id>", methods=["GET"])
    def api_job_status(job_id):
        with JOBS_LOCK:
            job = JOBS.get(job_id)
            if not job:
                return jsonify({"error": "Job not found"}), 404
            elapsed = job["elapsed"]
            if job["status"] == "running":
                elapsed = round(time.perf_counter() - job["started_at"], 2)
            resp = {
                "job_id": job_id,
                "status": job["status"],
                "stage": job["stage"],
                "stage_label": job["stage_label"],
                "detail": job["detail"],
                "progress": job["progress"],
                "elapsed": elapsed,
                "error": job["error"],
            }
            if job["status"] == "completed":
                resp["result"] = job["result"]
        return jsonify(resp)

    @app.route("/api/jobs/<job_id>/cancel", methods=["POST"])
    def api_job_cancel(job_id):
        with JOBS_LOCK:
            job = JOBS.get(job_id)
            if not job:
                return jsonify({"error": "Job not found"}), 404
            job["cancel_event"].set()
            job["status"] = "cancelling"
        return jsonify({"status": "cancelling"})

    @app.route("/api/rerender", methods=["POST"])
    def api_rerender():
        """Instantly re-render sheet/MIDI/piano roll for difficulty/instrument changes."""
        data = request.get_json(silent=True) or {}
        raw_notes = data.get("raw_notes") or data.get("notes") or []
        bpm = float(data.get("bpm", 120.0))
        key_name = data.get("key", "C Major")
        title = data.get("title", "Transcribed Score")
        base_name = secure_filename(data.get("base_name") or f"rerender_{uuid.uuid4().hex[:6]}")

        rendered = render_score_from_raw(
            raw_notes=raw_notes,
            tempo_bpm=bpm,
            key_name=key_name,
            output_dir=CACHE_DIR,
            base_name=base_name,
            title=title,
            difficulty=data.get("difficulty", "normal"),
            instrument_id=data.get("instrument_id", "piano"),
            pitch_mode=data.get("pitch_mode", "written"),
            include_tab=bool(data.get("include_tab", False)),
            note_density=data.get("note_density"),
            rhythmic_grid=data.get("rhythmic_grid"),
            simplification_strength=data.get("simplification_strength"),
        )
        return jsonify({
            "notes": rendered["playback_notes"],
            "notes_count": len(rendered["playback_notes"]),
            "notation_notes": rendered["notation_notes"],
            "notation_key": rendered["notation_key"],
            "instrument": rendered["instrument"],
            "pitch_mode": rendered["pitch_mode"],
            "include_tab": rendered["include_tab"],
            "adapted_out_of_range_count": rendered["adapted_out_of_range_count"],
            "musicxml_content": rendered["musicxml_content"],
            "midi_url": f"/api/download/midi/{rendered['midi_file']}",
            "musicxml_url": f"/api/download/musicxml/{rendered['musicxml_file']}",
        })

    @app.route("/api/export/pdf", methods=["POST"])
    def api_export_pdf():
        data = request.get_json(silent=True) or {}
        notes = data.get("notation_notes") or data.get("notes") or []
        title = data.get("title", "MUSICA Sheet Music")
        out_name = f"{secure_filename(title)[:40] or 'score'}_{uuid.uuid4().hex[:6]}.pdf"
        out_path = os.path.join(CACHE_DIR, out_name)
        export_sheet_pdf(
            notes=notes,
            output_path=out_path,
            title=title,
            tempo_bpm=float(data.get("bpm", 120.0)),
            key_name=data.get("notation_key") or data.get("key", "C Major"),
            instrument_id=data.get("instrument_id", "piano"),
            difficulty=data.get("difficulty", "normal"),
            pitch_mode=data.get("pitch_mode", "written"),
            include_tab=bool(data.get("include_tab", False)),
            include_metadata=bool(data.get("include_metadata", True)),
        )
        return send_file(out_path, as_attachment=True, download_name=f"{secure_filename(title) or 'MUSICA_Score'}.pdf", mimetype="application/pdf")

    @app.route("/api/export/mp4", methods=["POST"])
    def api_export_mp4():
        data = request.get_json(silent=True) or {}
        notes = data.get("notes") or []
        title = data.get("title", "MUSICA Piano Roll")
        out_name = f"{secure_filename(title)[:40] or 'pianoroll'}_{uuid.uuid4().hex[:6]}.mp4"
        out_path = os.path.join(CACHE_DIR, out_name)
        audio_file = data.get("audio_file")
        audio_path = os.path.join(CACHE_DIR, os.path.basename(audio_file)) if audio_file else None
        export_pianoroll_mp4(
            notes=notes,
            output_path=out_path,
            duration=float(data.get("duration", 10.0)),
            bpm=float(data.get("bpm", 120.0)),
            key_name=data.get("key", "C Major"),
            title=title,
            audio_path=audio_path,
            use_original_audio=bool(data.get("use_original_audio", False)),
        )
        return send_file(out_path, as_attachment=True, download_name=f"{secure_filename(title) or 'MUSICA_PianoRoll'}.mp4", mimetype="video/mp4")

    @app.route("/cache/<path:filename>")
    def serve_cache(filename):
        return send_from_directory(CACHE_DIR, filename)

    @app.route("/api/download/midi/<filename>")
    def download_midi(filename):
        safe_name = secure_filename(filename)
        path = os.path.join(CACHE_DIR, safe_name)
        if not os.path.exists(path):
            return "File not found", 404
        return send_file(path, as_attachment=True, download_name=safe_name, mimetype="audio/midi")

    @app.route("/api/download/musicxml/<filename>")
    def download_musicxml(filename):
        safe_name = secure_filename(filename)
        path = os.path.join(CACHE_DIR, safe_name)
        if not os.path.exists(path):
            return "File not found", 404
        return send_file(path, as_attachment=True, download_name=safe_name, mimetype="application/vnd.recordare.musicxml+xml")

    return app


class DesktopBridge:
    """Native Windows file dialog bridge exposed to JavaScript via PyWebView."""

    def __init__(self):
        self.window = None

    def attach_window(self, win):
        self.window = win

    def _default_dir(self):
        cfg = settings_store.load()
        d = cfg.get("general", {}).get("default_save_dir") or os.path.expanduser("~")
        os.makedirs(d, exist_ok=True)
        return d

    def pick_audio_file(self):
        import webview
        if not self.window:
            return None
        res = self.window.create_file_dialog(
            webview.FileDialog.OPEN,
            directory=os.path.expanduser("~"),
            allow_multiple=False,
            file_types=("Audio Files (*.wav;*.mp3;*.flac;*.ogg;*.m4a;*.aac;*.aiff;*.wma)", "All Files (*.*)"),
        )
        if res and len(res) > 0:
            return res[0]
        return None

    def pick_folder(self):
        import webview
        if not self.window:
            return None
        res = self.window.create_file_dialog(
            webview.FileDialog.FOLDER,
            directory=self._default_dir(),
        )
        if res and len(res) > 0:
            return res[0]
        return None

    def export_pdf_dialog(self, payload):
        import webview
        if not self.window:
            return {"cancelled": True}
        title = (payload or {}).get("title") or "MUSICA_Score"
        safe_base = secure_filename(title) or "MUSICA_Score"
        res = self.window.create_file_dialog(
            webview.FileDialog.SAVE,
            directory=self._default_dir(),
            save_filename=f"{safe_base}.pdf",
            file_types=("PDF Document (*.pdf)",),
        )
        if not res:
            return {"cancelled": True}
        save_path = res[0] if isinstance(res, (list, tuple)) else res
        if not save_path.lower().endswith(".pdf"):
            save_path += ".pdf"

        notes = payload.get("notation_notes") or payload.get("notes") or []
        export_sheet_pdf(
            notes=notes,
            output_path=save_path,
            title=title,
            tempo_bpm=float(payload.get("bpm", 120.0)),
            key_name=payload.get("notation_key") or payload.get("key", "C Major"),
            instrument_id=payload.get("instrument_id", "piano"),
            difficulty=payload.get("difficulty", "normal"),
            pitch_mode=payload.get("pitch_mode", "written"),
            include_tab=bool(payload.get("include_tab", False)),
            include_metadata=bool(payload.get("include_metadata", True)),
        )
        return {"cancelled": False, "saved_path": save_path}

    def export_mp4_dialog(self, payload):
        import webview
        if not self.window:
            return {"cancelled": True}
        title = (payload or {}).get("title") or "MUSICA_PianoRoll"
        safe_base = secure_filename(title) or "MUSICA_PianoRoll"
        res = self.window.create_file_dialog(
            webview.FileDialog.SAVE,
            directory=self._default_dir(),
            save_filename=f"{safe_base}.mp4",
            file_types=("MP4 Video (*.mp4)",),
        )
        if not res:
            return {"cancelled": True}
        save_path = res[0] if isinstance(res, (list, tuple)) else res
        if not save_path.lower().endswith(".mp4"):
            save_path += ".mp4"

        audio_file = payload.get("audio_file")
        audio_path = os.path.join(CACHE_DIR, os.path.basename(audio_file)) if audio_file else None
        export_pianoroll_mp4(
            notes=payload.get("notes") or [],
            output_path=save_path,
            duration=float(payload.get("duration", 10.0)),
            bpm=float(payload.get("bpm", 120.0)),
            key_name=payload.get("key", "C Major"),
            title=title,
            audio_path=audio_path,
            use_original_audio=bool(payload.get("use_original_audio", False)),
        )
        return {"cancelled": False, "saved_path": save_path}

    def export_midi_dialog(self, payload):
        import webview
        if not self.window:
            return {"cancelled": True}
        title = (payload or {}).get("title") or "MUSICA_Track"
        safe_base = secure_filename(title) or "MUSICA_Track"
        res = self.window.create_file_dialog(
            webview.FileDialog.SAVE,
            directory=self._default_dir(),
            save_filename=f"{safe_base}.mid",
            file_types=("Standard MIDI (*.mid)",),
        )
        if not res:
            return {"cancelled": True}
        save_path = res[0] if isinstance(res, (list, tuple)) else res
        if not save_path.lower().endswith(".mid"):
            save_path += ".mid"

        create_midi_file(
            notes=payload.get("notes") or [],
            tempo_bpm=float(payload.get("bpm", 120.0)),
            output_path=save_path,
            gm_program=int((payload.get("instrument") or {}).get("gm_program", 0)),
            track_title=title,
        )
        return {"cancelled": False, "saved_path": save_path}

    def export_musicxml_dialog(self, payload):
        import webview
        if not self.window:
            return {"cancelled": True}
        title = (payload or {}).get("title") or "MUSICA_Score"
        safe_base = secure_filename(title) or "MUSICA_Score"
        res = self.window.create_file_dialog(
            webview.FileDialog.SAVE,
            directory=self._default_dir(),
            save_filename=f"{safe_base}.musicxml",
            file_types=("MusicXML Score (*.musicxml)",),
        )
        if not res:
            return {"cancelled": True}
        save_path = res[0] if isinstance(res, (list, tuple)) else res
        if not save_path.lower().endswith(".musicxml"):
            save_path += ".musicxml"

        xml_str = payload.get("musicxml_content")
        if xml_str:
            with open(save_path, "w", encoding="utf-8") as f:
                f.write(xml_str)
        else:
            create_musicxml(
                notes=payload.get("notation_notes") or payload.get("notes") or [],
                tempo_bpm=float(payload.get("bpm", 120.0)),
                key_name=payload.get("notation_key") or payload.get("key", "C Major"),
                output_path=save_path,
                title=title,
                instrument_id=payload.get("instrument_id", "piano"),
                pitch_mode=payload.get("pitch_mode", "written"),
                include_tab=bool(payload.get("include_tab", False)),
            )
        return {"cancelled": False, "saved_path": save_path}


def _find_free_local_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _cleanup_on_exit(server):
    with JOBS_LOCK:
        for job in JOBS.values():
            if job.get("cancel_event"):
                job["cancel_event"].set()
    try:
        server.shutdown()
    except Exception:
        pass
    try:
        shutil.rmtree(CACHE_DIR, ignore_errors=True)
    except Exception:
        pass


def _webview2_runtime_available():
    """Return True when Microsoft's Edge WebView2 runtime is registered."""
    if os.name != "nt":
        return True
    try:
        import winreg
        roots = (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER)
        key_paths = (
            r"SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}",
            r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}",
        )
        for root in roots:
            for key_path in key_paths:
                try:
                    with winreg.OpenKey(root, key_path) as key:
                        version, _ = winreg.QueryValueEx(key, "pv")
                        if version:
                            candidates = []
                            program_files = os.environ.get("ProgramFiles")
                            program_files_x86 = os.environ.get("ProgramFiles(x86)")
                            local_app_data = os.environ.get("LOCALAPPDATA")
                            for base in (program_files, program_files_x86):
                                if base:
                                    candidates.append(os.path.join(base, "Microsoft", "EdgeWebView", "Application", str(version), "msedgewebview2.exe"))
                            if local_app_data:
                                candidates.append(os.path.join(local_app_data, "Microsoft", "EdgeWebView", "Application", str(version), "msedgewebview2.exe"))
                            if any(os.path.isfile(path) for path in candidates):
                                return True
                except OSError:
                    continue
    except Exception:
        return True
    return False


def main():
    port = _find_free_local_port()
    flask_app = create_desktop_flask_app()
    server = make_server("127.0.0.1", port, flask_app, threaded=True)

    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()

    url = f"http://127.0.0.1:{port}/"

    if "--headless-test" in sys.argv:
        print(f"MUSICA Desktop backend running locally on {url}")
        try:
            while True:
                time.sleep(0.5)
        except KeyboardInterrupt:
            _cleanup_on_exit(server)
        return

    if not _webview2_runtime_available():
        log_path = os.path.join(DATA_DIR, "startup.log")
        with open(log_path, "a", encoding="utf-8") as log:
            log.write(
                f"{datetime.datetime.now(datetime.timezone.utc).isoformat()} "
                "Microsoft Edge WebView2 Runtime is not installed\n"
            )
        webbrowser.open(url)
        try:
            while True:
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            _cleanup_on_exit(server)
        return

    try:
        import webview

        bridge = DesktopBridge()
        window = webview.create_window(
            title=f"MUSICA v{__version__} — Offline Music Transcription Studio",
            url=url,
            width=1360,
            height=860,
            min_size=(980, 660),
            resizable=True,
            background_color="#07090e",
            js_api=bridge,
        )
        bridge.attach_window(window)

        def on_closed():
            _cleanup_on_exit(server)

        window.events.closed += on_closed

        start_kwargs = {"debug": False}
        if os.path.exists(ICON_PATH):
            start_kwargs["icon"] = ICON_PATH

        try:
            webview.start(**start_kwargs)
        except TypeError:
            # Older pywebview versions may not accept icon= on start()
            webview.start(debug=False)
    except Exception as exc:
        # WebView2 may be absent or damaged. Opening the app in the user's
        # browser keeps the same local-only interface usable instead of
        # showing a permanent black PyWebView window.
        log_path = os.path.join(DATA_DIR, "startup.log")
        with open(log_path, "a", encoding="utf-8") as log:
            log.write(f"{datetime.datetime.now(datetime.timezone.utc).isoformat()} {exc}\n")
        webbrowser.open(url)
        try:
            while True:
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
    finally:
        _cleanup_on_exit(server)


if __name__ == "__main__":
    main()
