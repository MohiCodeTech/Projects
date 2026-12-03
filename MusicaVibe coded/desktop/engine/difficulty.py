"""
MUSICA - Sheet Music Difficulty & Representation Simplification
Controls notation density, rhythmic grid, and chord simplification WITHOUT
ever inventing or fabricating extra notes.
"""

from .note_utils import midi_to_note_name

DIFFICULTY_PRESETS = {
    "easy": {
        "id": "easy",
        "label": "Easy",
        "description": "Beginner-friendly: quarter/eighth grid, reduced chord density, cleaner spacing.",
        "rhythmic_grid": "eighth",         # quantize to eighth or quarter notes
        "note_density": 0.55,              # drop weakest inner chord voices
        "simplification_strength": 0.75,   # merge micro-gaps, drop < 0.16s ornaments
        "max_polyphony": 2,
        "min_duration_sec": 0.16,
    },
    "normal": {
        "id": "normal",
        "label": "Normal",
        "description": "Balanced sheet music: preserves core harmony, melody, and natural rhythms.",
        "rhythmic_grid": "sixteenth",
        "note_density": 0.85,
        "simplification_strength": 0.35,
        "max_polyphony": 4,
        "min_duration_sec": 0.09,
    },
    "hard": {
        "id": "hard",
        "label": "Hard",
        "description": "Full detail: retains detected polyphony, rapid passages, and rhythmic nuance.",
        "rhythmic_grid": "sixteenth",
        "note_density": 1.0,
        "simplification_strength": 0.0,
        "max_polyphony": 6,
        "min_duration_sec": 0.06,
    },
}


def apply_difficulty_settings(
    raw_notes,
    tempo_bpm=120.0,
    key_name="C Major",
    difficulty="normal",
    note_density=None,
    rhythmic_grid=None,
    simplification_strength=None,
):
    """
    Filter and quantize raw transcribed notes according to difficulty preset and/or
    manual user controls. Never invents notes that were not in raw_notes.
    """
    preset = DIFFICULTY_PRESETS.get((difficulty or "normal").lower(), DIFFICULTY_PRESETS["normal"])

    eff_density = float(note_density) if note_density is not None else preset["note_density"]
    eff_density = max(0.2, min(1.0, eff_density))

    eff_grid = rhythmic_grid or preset["rhythmic_grid"]
    eff_simp = float(simplification_strength) if simplification_strength is not None else preset["simplification_strength"]
    eff_simp = max(0.0, min(1.0, eff_simp))

    # Determine grid step in beats
    grid_beats_map = {
        "quarter": 1.0,
        "eighth": 0.5,
        "sixteenth": 0.25,
        "raw": 0.0,
    }
    step_beats = grid_beats_map.get(eff_grid, 0.25)
    if eff_simp >= 0.8 and step_beats < 0.5:
        step_beats = 0.5

    sec_per_beat = 60.0 / max(20.0, float(tempo_bpm or 120.0))
    grid_sec = step_beats * sec_per_beat

    # Minimum duration filter (only removes tiny ornaments/artifacts, never adds notes)
    min_dur = preset["min_duration_sec"] * (0.6 + 0.8 * eff_simp)
    if difficulty == "hard" and eff_simp == 0.0:
        min_dur = 0.05

    filtered = [dict(n) for n in (raw_notes or []) if float(n.get("duration", 0)) >= min_dur]
    if not filtered and raw_notes:
        filtered = [dict(n) for n in raw_notes]

    # Quantize start & duration if grid_sec > 0
    if grid_sec > 0 and eff_simp > 0.05:
        for n in filtered:
            raw_start = float(n["start"])
            raw_dur = float(n["duration"])
            q_start = round(raw_start / grid_sec) * grid_sec
            q_dur = max(grid_sec, round(raw_dur / grid_sec) * grid_sec)
            # Blend based on simplification strength (full snap when >= 0.3)
            if eff_simp >= 0.3:
                n["start"] = round(q_start, 3)
                n["duration"] = round(q_dur, 3)
            else:
                blend = eff_simp / 0.3
                n["start"] = round(raw_start + (q_start - raw_start) * blend, 3)
                n["duration"] = round(max(0.06, raw_dur + (q_dur - raw_dur) * blend), 3)

    # Group into simultaneous onset clusters and apply polyphony / density reduction
    filtered.sort(key=lambda x: (x["start"], x["pitch"]))
    clusters = []
    tol = 0.04 if eff_simp < 0.5 else max(0.04, grid_sec * 0.45)

    for n in filtered:
        if not clusters or abs(n["start"] - clusters[-1][0]["start"]) > tol:
            clusters.append([n])
        else:
            # Align start inside cluster cleanly
            n["start"] = clusters[-1][0]["start"]
            clusters[-1].append(n)

    result = []
    max_voices = max(1, int(round(1 + (preset["max_polyphony"] - 1) * eff_density)))
    if difficulty == "hard" and eff_density >= 0.99:
        max_voices = 8

    for cluster in clusters:
        # Deduplicate same pitch within cluster
        by_pitch = {}
        for item in cluster:
            p = int(item["pitch"])
            if p not in by_pitch or item["duration"] > by_pitch[p]["duration"]:
                by_pitch[p] = item
        unique_notes = sorted(by_pitch.values(), key=lambda x: x["pitch"])

        if len(unique_notes) > max_voices:
            # Preserve highest melody note + lowest bass note, then strongest velocities
            selected = [unique_notes[-1]]
            if max_voices >= 2 and len(unique_notes) > 1:
                selected.append(unique_notes[0])
            remaining = [u for u in unique_notes[1:-1]]
            remaining.sort(key=lambda x: x.get("velocity", 0.8), reverse=True)
            selected.extend(remaining[: max(0, max_voices - len(selected))])
            unique_notes = sorted(selected, key=lambda x: x["pitch"])

        for u in unique_notes:
            result.append({
                "pitch": int(u["pitch"]),
                "name": midi_to_note_name(int(u["pitch"]), key_name=key_name),
                "start": round(max(0.0, float(u["start"])), 3),
                "duration": round(max(0.05, float(u["duration"])), 3),
                "velocity": round(float(u.get("velocity", 0.8)), 2),
            })

    result.sort(key=lambda x: (x["start"], x["pitch"]))
    return result
