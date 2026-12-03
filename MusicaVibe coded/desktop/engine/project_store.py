"""
MUSICA 2.0 - Local Project Persistence Store
Saves and manages user transcription projects atomically on the user's Windows PC.
Each project includes metadata, raw_notes baseline, rendered MusicXML/MIDI,
and a local audio copy so projects survive app updates and source file moves.
"""

import datetime
import json
import os
import shutil
import uuid

from .settings_store import get_app_data_dir


class ProjectStore:
    def __init__(self, data_dir=None):
        self.data_dir = data_dir or get_app_data_dir()
        self.projects_dir = os.path.join(self.data_dir, "projects")
        os.makedirs(self.projects_dir, exist_ok=True)

    def _project_folder(self, project_id):
        safe_id = "".join(c for c in str(project_id) if c.isalnum() or c in ("-", "_"))
        if not safe_id:
            raise ValueError("Invalid project id.")
        return os.path.join(self.projects_dir, safe_id)

    def _atomic_write_json(self, target_path, payload):
        tmp_path = target_path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, target_path)

    def save_project(self, project_data, audio_src_path=None):
        """Save or update a local transcription project atomically."""
        project_id = project_data.get("id") or f"proj_{uuid.uuid4().hex[:10]}"
        folder = self._project_folder(project_id)
        os.makedirs(folder, exist_ok=True)

        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        existing = None
        meta_file = os.path.join(folder, "project.json")
        if os.path.exists(meta_file):
            try:
                with open(meta_file, "r", encoding="utf-8") as f:
                    existing = json.load(f)
            except Exception:
                existing = None

        audio_filename = project_data.get("audio_file") or (existing.get("audio_file") if existing else None)
        if audio_src_path and os.path.exists(audio_src_path):
            ext = os.path.splitext(audio_src_path)[1] or ".wav"
            dest_audio_name = f"audio{ext}"
            dest_audio_path = os.path.join(folder, dest_audio_name)
            if os.path.abspath(audio_src_path) != os.path.abspath(dest_audio_path):
                shutil.copy2(audio_src_path, dest_audio_path)
            audio_filename = dest_audio_name

        record = {
            "schema_version": 2,
            "id": project_id,
            "title": (project_data.get("title") or "Untitled Track").strip()[:120],
            "favorite": bool(project_data.get("favorite", existing.get("favorite", False) if existing else False)),
            "folder_tag": (project_data.get("folder_tag") or (existing.get("folder_tag", "General") if existing else "General")).strip()[:40],
            "created_at": existing.get("created_at", now_iso) if existing else now_iso,
            "updated_at": now_iso,
            "bpm": float(project_data.get("bpm", 120.0)),
            "tempo": float(project_data.get("tempo", project_data.get("bpm", 120.0))),
            "key": project_data.get("key", "C Major"),
            "notation_key": project_data.get("notation_key", project_data.get("key", "C Major")),
            "duration": float(project_data.get("duration", 0.0)),
            "mode": project_data.get("mode", "polyphonic"),
            "difficulty": project_data.get("difficulty", "normal"),
            "instrument_id": project_data.get("instrument_id", "piano"),
            "pitch_mode": project_data.get("pitch_mode", "written"),
            "include_tab": bool(project_data.get("include_tab", False)),
            "playback_settings": project_data.get("playback_settings", {
                "speed": 1.0,
                "volume": 0.8,
                "source": "synth",
                "synth_preset": "acoustic_piano",
                "metronome": False,
            }),
            "beat_times": project_data.get("beat_times", []),
            "raw_notes": project_data.get("raw_notes", []),
            "notes": project_data.get("notes", []),
            "notation_notes": project_data.get("notation_notes", []),
            "notes_count": len(project_data.get("notes", [])),
            "musicxml_content": project_data.get("musicxml_content", ""),
            "audio_file": audio_filename,
            "processing_time": float(project_data.get("processing_time", 0.0)),
        }

        self._atomic_write_json(meta_file, record)
        return record

    def list_projects(self):
        """Return lightweight summaries of all valid local projects, newest first."""
        items = []
        if not os.path.exists(self.projects_dir):
            return items
        for entry in os.listdir(self.projects_dir):
            p_file = os.path.join(self.projects_dir, entry, "project.json")
            if not os.path.isfile(p_file):
                continue
            try:
                with open(p_file, "r", encoding="utf-8") as f:
                    d = json.load(f)
                items.append({
                    "id": d.get("id", entry),
                    "title": d.get("title", "Untitled"),
                    "favorite": bool(d.get("favorite", False)),
                    "folder_tag": d.get("folder_tag", "General"),
                    "created_at": d.get("created_at", ""),
                    "updated_at": d.get("updated_at", ""),
                    "bpm": d.get("bpm", 120.0),
                    "key": d.get("key", "C Major"),
                    "duration": d.get("duration", 0.0),
                    "notes_count": d.get("notes_count", len(d.get("notes", []))),
                    "difficulty": d.get("difficulty", "normal"),
                    "instrument_id": d.get("instrument_id", "piano"),
                })
            except Exception:
                continue
        items.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
        return items

    def load_project(self, project_id):
        folder = self._project_folder(project_id)
        p_file = os.path.join(folder, "project.json")
        if not os.path.exists(p_file):
            return None
        with open(p_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        if data.get("audio_file"):
            data["audio_path"] = os.path.join(folder, data["audio_file"])
        return data

    def rename_project(self, project_id, new_title, new_tag=None):
        data = self.load_project(project_id)
        if not data:
            return None
        if new_title:
            data["title"] = new_title.strip()[:120]
        if new_tag is not None:
            data["folder_tag"] = new_tag.strip()[:40] or "General"
        return self.save_project(data)

    def toggle_favorite(self, project_id):
        data = self.load_project(project_id)
        if not data:
            return None
        data["favorite"] = not bool(data.get("favorite", False))
        return self.save_project(data)

    def delete_project(self, project_id):
        folder = self._project_folder(project_id)
        if os.path.exists(folder):
            shutil.rmtree(folder, ignore_errors=True)
            return True
        return False
