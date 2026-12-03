"""
MUSICA 2.0 - Local Settings & Personalization Store
Persists user preferences atomically in %LOCALAPPDATA%/MUSICA/settings.json.
"""

import copy
import json
import os


def get_app_data_dir():
    """Return the local Windows user data directory for MUSICA."""
    override = os.environ.get("MUSICA_DATA_DIR")
    if override:
        base = override
    else:
        local_app_data = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        base = os.path.join(local_app_data, "MUSICA")
    os.makedirs(base, exist_ok=True)
    return base


DEFAULT_SETTINGS = {
    "schema_version": 2,
    "appearance": {
        "theme": "dark",          # dark, light, system
        "accent_color": "#8b5cf6",
        "ui_scale": 1.0,          # 0.85 .. 1.25
        "sheet_zoom": 1.0,
        "pianoroll_zoom": 140,
    },
    "transcription": {
        "default_mode": "polyphonic",
        "default_difficulty": "normal",
        "default_instrument": "piano",
        "default_pitch_mode": "written",
        "default_include_tab": False,
        "notation_style": "grand_staff",  # grand_staff, compact
        "sensitivity": 0.55,
    },
    "playback": {
        "synth_preset": "acoustic_piano",  # acoustic_piano, electric_keys, warm_pad
        "volume": 0.8,
        "speed": 1.0,
        "metronome_enabled": False,
        "loop_enabled": False,
        "default_source": "synth",         # synth, audio, both
    },
    "general": {
        "default_save_dir": os.path.join(os.path.expanduser("~"), "Documents", "MUSICA"),
        "auto_save_projects": True,
        "notifications_enabled": True,
        "startup_view": "dashboard",       # dashboard, transcribe, projects
        "shortcuts": {
            "play_pause": "Space",
            "stop": "Escape",
            "export_pdf": "Ctrl+P",
            "save_project": "Ctrl+S",
        },
    },
}


def _deep_merge(defaults, loaded):
    out = copy.deepcopy(defaults)
    if not isinstance(loaded, dict):
        return out
    for k, v in loaded.items():
        if k in out and isinstance(out[k], dict) and isinstance(v, dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


class SettingsStore:
    def __init__(self, data_dir=None):
        self.data_dir = data_dir or get_app_data_dir()
        os.makedirs(self.data_dir, exist_ok=True)
        self.file_path = os.path.join(self.data_dir, "settings.json")

    def load(self):
        if not os.path.exists(self.file_path):
            settings = copy.deepcopy(DEFAULT_SETTINGS)
            self.save(settings)
            return settings
        try:
            with open(self.file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return _deep_merge(DEFAULT_SETTINGS, data)
        except Exception:
            # Recover gracefully if file was corrupted
            backup_path = self.file_path + ".corrupted"
            try:
                if os.path.exists(self.file_path):
                    os.replace(self.file_path, backup_path)
            except Exception:
                pass
            settings = copy.deepcopy(DEFAULT_SETTINGS)
            self.save(settings)
            return settings

    def save(self, settings):
        merged = _deep_merge(DEFAULT_SETTINGS, settings)
        tmp_path = self.file_path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(merged, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, self.file_path)
        return merged

    def reset(self):
        settings = copy.deepcopy(DEFAULT_SETTINGS)
        return self.save(settings)
