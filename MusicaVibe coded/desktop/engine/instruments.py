"""
MUSICA - Instrument Profiles, Playable Ranges, Clefs, Transposition & Guitar TAB
Adapts transcribed notes to each instrument's authentic notation conventions.
"""

from .note_utils import (
    SHARP_NAMES,
    FLAT_NAMES,
    clamp_midi,
    midi_to_note_name,
    normalize_key_name,
    get_key_fifths,
)

# Standard Guitar Tuning (MIDI): E2=40, A2=45, D3=50, G3=55, B3=59, E4=64
# Ordered from string 1 (highest E4) to string 6 (lowest E2) for MusicXML <string> 1..6
GUITAR_STANDARD_TUNING = [
    (1, 64),  # E4
    (2, 59),  # B3
    (3, 55),  # G3
    (4, 50),  # D3
    (5, 45),  # A2
    (6, 40),  # E2
]

INSTRUMENTS = {
    "piano": {
        "id": "piano",
        "name": "Piano",
        "icon": "🎹",
        "family": "Keyboard",
        "staves": 2,
        "clefs": [{"sign": "G", "line": 2, "octave_change": 0}, {"sign": "F", "line": 4, "octave_change": 0}],
        "min_midi": 21,   # A0
        "max_midi": 108,  # C8
        "max_polyphony": 6,
        "transposition_semitones": 0,  # Written = Concert
        "transposition_diatonic": 0,
        "supports_transposition_toggle": False,
        "supports_tab": False,
        "gm_program": 0,
        "voice_strategy": "full",
        "status": "full",
        "notes_label": "Grand Staff (Treble & Bass)",
    },
    "guitar": {
        "id": "guitar",
        "name": "Guitar",
        "icon": "🎸",
        "family": "Plucked Strings",
        "staves": 1,
        "clefs": [{"sign": "G", "line": 2, "octave_change": -1}],
        "min_midi": 40,   # E2
        "max_midi": 88,   # E6
        "max_polyphony": 6,
        "transposition_semitones": 0,
        "transposition_diatonic": 0,
        "supports_transposition_toggle": False,
        "supports_tab": True,
        "gm_program": 24,  # Acoustic Guitar (Nylon)
        "voice_strategy": "full",
        "status": "full",
        "notes_label": "Treble (8vb) + Standard TAB",
    },
    "violin": {
        "id": "violin",
        "name": "Violin",
        "icon": "🎻",
        "family": "Bowed Strings",
        "staves": 1,
        "clefs": [{"sign": "G", "line": 2, "octave_change": 0}],
        "min_midi": 55,   # G3
        "max_midi": 100,  # E7
        "max_polyphony": 2,
        "transposition_semitones": 0,
        "transposition_diatonic": 0,
        "supports_transposition_toggle": False,
        "supports_tab": False,
        "gm_program": 40,
        "voice_strategy": "melody_top",
        "status": "full",
        "notes_label": "Treble Clef (G3–E7)",
    },
    "viola": {
        "id": "viola",
        "name": "Viola",
        "icon": "🎻",
        "family": "Bowed Strings",
        "staves": 1,
        "clefs": [{"sign": "C", "line": 3, "octave_change": 0}],  # Alto clef
        "min_midi": 48,   # C3
        "max_midi": 88,   # E6
        "max_polyphony": 2,
        "transposition_semitones": 0,
        "transposition_diatonic": 0,
        "supports_transposition_toggle": False,
        "supports_tab": False,
        "gm_program": 41,
        "voice_strategy": "melody_top",
        "status": "full",
        "notes_label": "Alto Clef (C3–E6)",
    },
    "cello": {
        "id": "cello",
        "name": "Cello",
        "icon": "🎻",
        "family": "Bowed Strings",
        "staves": 1,
        "clefs": [{"sign": "F", "line": 4, "octave_change": 0}],
        "min_midi": 36,   # C2
        "max_midi": 81,   # A5
        "max_polyphony": 2,
        "transposition_semitones": 0,
        "transposition_diatonic": 0,
        "supports_transposition_toggle": False,
        "supports_tab": False,
        "gm_program": 42,
        "voice_strategy": "bass_or_melody",
        "status": "full",
        "notes_label": "Bass Clef (C2–A5)",
    },
    "flute": {
        "id": "flute",
        "name": "Flute",
        "icon": "🎶",
        "family": "Woodwinds",
        "staves": 1,
        "clefs": [{"sign": "G", "line": 2, "octave_change": 0}],
        "min_midi": 60,   # C4
        "max_midi": 98,   # D7
        "max_polyphony": 1,
        "transposition_semitones": 0,
        "transposition_diatonic": 0,
        "supports_transposition_toggle": False,
        "supports_tab": False,
        "gm_program": 73,
        "voice_strategy": "monophonic_lead",
        "status": "full",
        "notes_label": "Treble Clef (C4–D7, Solo)",
    },
    "clarinet": {
        "id": "clarinet",
        "name": "Clarinet (Bb)",
        "icon": "🎵",
        "family": "Woodwinds",
        "staves": 1,
        "clefs": [{"sign": "G", "line": 2, "octave_change": 0}],
        "min_midi": 50,   # D3 concert -> E3 written
        "max_midi": 91,   # G6 concert -> A6 written
        "max_polyphony": 1,
        "transposition_semitones": 2,   # Written is +2 semitones above concert
        "transposition_diatonic": 1,
        "supports_transposition_toggle": True,
        "supports_tab": False,
        "gm_program": 71,
        "voice_strategy": "monophonic_lead",
        "status": "full",
        "notes_label": "Treble Clef (Bb Transposing)",
    },
    "trumpet": {
        "id": "trumpet",
        "name": "Trumpet (Bb)",
        "icon": "🎺",
        "family": "Brass",
        "staves": 1,
        "clefs": [{"sign": "G", "line": 2, "octave_change": 0}],
        "min_midi": 52,   # E3 concert -> F#3 written
        "max_midi": 84,   # C6 concert -> D6 written
        "max_polyphony": 1,
        "transposition_semitones": 2,   # Written is +2 semitones above concert
        "transposition_diatonic": 1,
        "supports_transposition_toggle": True,
        "supports_tab": False,
        "gm_program": 56,
        "voice_strategy": "monophonic_lead",
        "status": "full",
        "notes_label": "Treble Clef (Bb Transposing)",
    },
    "saxophone": {
        "id": "saxophone",
        "name": "Alto Saxophone (Eb)",
        "icon": "🎷",
        "family": "Woodwinds",
        "staves": 1,
        "clefs": [{"sign": "G", "line": 2, "octave_change": 0}],
        "min_midi": 49,   # Db3 concert -> Bb3 written
        "max_midi": 80,   # Ab5 concert -> F6 written
        "max_polyphony": 1,
        "transposition_semitones": 9,   # Written is +9 semitones (major 6th) above concert
        "transposition_diatonic": 5,
        "supports_transposition_toggle": True,
        "supports_tab": False,
        "gm_program": 65,
        "voice_strategy": "monophonic_lead",
        "status": "full",
        "notes_label": "Treble Clef (Eb Transposing)",
    },
    "bass_guitar": {
        "id": "bass_guitar",
        "name": "Bass Guitar",
        "icon": "🎸",
        "family": "Plucked Strings",
        "staves": 1,
        "clefs": [{"sign": "F", "line": 4, "octave_change": -1}],
        "min_midi": 28,   # E1
        "max_midi": 67,   # G4
        "max_polyphony": 1,
        "transposition_semitones": 0,
        "transposition_diatonic": 0,
        "supports_transposition_toggle": False,
        "supports_tab": False,
        "gm_program": 33,  # Electric Bass (Finger)
        "voice_strategy": "bass_lowest",
        "status": "full",
        "notes_label": "Bass Clef (8vb, Low Register)",
    },
}


def get_instrument(instrument_id):
    """Return instrument specification dict, defaulting safely to piano."""
    return INSTRUMENTS.get((instrument_id or "piano").lower(), INSTRUMENTS["piano"])


def list_instruments():
    """Return all supported instrument definitions ordered for UI display."""
    order = [
        "piano", "guitar", "violin", "viola", "cello",
        "flute", "clarinet", "trumpet", "saxophone", "bass_guitar"
    ]
    return [INSTRUMENTS[k] for k in order]


def fold_pitch_to_range(pitch, min_midi, max_midi):
    """Shift pitch by octaves so it falls within [min_midi, max_midi] cleanly."""
    p = clamp_midi(pitch, min_midi=0, max_midi=127)
    if p is None:
        return None
    while p < min_midi:
        p += 12
    while p > max_midi:
        p -= 12
    return max(min_midi, min(max_midi, p))


def transpose_key_name(key_name, semitones):
    """Transpose a key signature name by a semitone interval (for written pitch)."""
    norm = normalize_key_name(key_name)
    parts = norm.split()
    if len(parts) < 2:
        return norm
    root, mode = parts[0], parts[1]
    all_roots = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
    sharp_to_canon = {"C#": "Db", "D#": "Eb", "Gb": "F#", "G#": "Ab", "A#": "Bb"}
    root_canon = sharp_to_canon.get(root, root)
    idx = all_roots.index(root_canon) if root_canon in all_roots else 0
    new_root = all_roots[(idx + semitones) % 12]
    return normalize_key_name(f"{new_root} {mode}")


def assign_guitar_tab(midi_pitch):
    """
    Map a concert MIDI pitch (E2=40..E6=88) to optimal (string, fret) on standard guitar.
    Returns (string_num 1..6, fret 0..24) or None if out of guitar range.
    """
    p = clamp_midi(midi_pitch, min_midi=40, max_midi=88)
    if p is None:
        return None
    best = None
    best_score = 999
    for string_num, open_midi in GUITAR_STANDARD_TUNING:
        fret = p - open_midi
        if 0 <= fret <= 24:
            # Prefer lower frets (first/middle position 0..7)
            score = fret + (0 if fret <= 5 else (fret - 5) * 0.6)
            if score < best_score:
                best_score = score
                best = (string_num, fret)
    return best


def adapt_notes_for_instrument(
    notes,
    instrument_id="piano",
    key_name="C Major",
    pitch_mode="written",
    include_tab=False,
):
    """
    Adapt canonical concert-pitch notes for a selected instrument.

    Returns dict:
        playback_notes: concert-pitch notes adapted to instrument polyphony/range
        notation_notes: notes ready for MusicXML/PDF (transposed if pitch_mode == 'written')
        notation_key: key signature for sheet music
        instrument: instrument metadata dict
        include_tab: bool
        adapted_out_of_range_count: int
    """
    inst = get_instrument(instrument_id)
    min_m = inst["min_midi"]
    max_m = inst["max_midi"]
    strategy = inst["voice_strategy"]
    max_poly = inst["max_polyphony"]
    semitone_shift = inst["transposition_semitones"] if (pitch_mode == "written" and inst["supports_transposition_toggle"]) else 0

    # Group notes into simultaneous onset buckets (25ms tolerance) for voice selection
    sorted_notes = sorted(notes or [], key=lambda n: (float(n.get("start", 0.0)), int(n.get("pitch", 60))))
    buckets = []
    for n in sorted_notes:
        t = float(n.get("start", 0.0))
        if not buckets or abs(t - buckets[-1][0]) > 0.03:
            buckets.append((t, [n]))
        else:
            buckets[-1][1].append(n)

    playback_notes = []
    adapted_count = 0

    for _, group in buckets:
        if strategy == "monophonic_lead":
            # Keep highest note (melody line)
            chosen = [max(group, key=lambda x: (x["pitch"], x.get("velocity", 0.8)))]
        elif strategy == "melody_top":
            # Keep top 1-2 notes
            chosen = sorted(group, key=lambda x: x["pitch"], reverse=True)[:max_poly]
        elif strategy == "bass_lowest":
            # Keep lowest note (bassline)
            chosen = [min(group, key=lambda x: x["pitch"])]
        elif strategy == "bass_or_melody":
            # Keep bass or highest/lowest pair within cello range
            chosen = sorted(group, key=lambda x: x["pitch"])[:max_poly]
        else:
            # Piano / Guitar: keep top N by velocity/musical balance
            chosen = sorted(group, key=lambda x: x.get("velocity", 0.8), reverse=True)[:max_poly]
            chosen.sort(key=lambda x: x["pitch"])

        for n in chosen:
            orig_p = int(n["pitch"])
            folded_p = fold_pitch_to_range(orig_p, min_m, max_m)
            if folded_p != orig_p:
                adapted_count += 1
            pb_note = {
                "pitch": folded_p,
                "name": midi_to_note_name(folded_p, key_name=key_name),
                "start": float(n["start"]),
                "duration": float(n["duration"]),
                "velocity": float(n.get("velocity", 0.8)),
            }
            playback_notes.append(pb_note)

    # Deduplicate any identical pitches landed on the same onset after octave folding
    dedup_pb = []
    seen = set()
    for n in sorted(playback_notes, key=lambda x: (x["start"], x["pitch"])):
        key = (round(n["start"], 2), n["pitch"])
        if key not in seen:
            seen.add(key)
            dedup_pb.append(n)
    playback_notes = dedup_pb

    notation_key = transpose_key_name(key_name, semitone_shift) if semitone_shift else normalize_key_name(key_name)
    notation_notes = []
    for n in playback_notes:
        written_p = clamp_midi(n["pitch"] + semitone_shift, min_midi=0, max_midi=127)
        item = {
            "pitch": written_p,
            "concert_pitch": n["pitch"],
            "name": midi_to_note_name(written_p, key_name=notation_key),
            "start": n["start"],
            "duration": n["duration"],
            "velocity": n["velocity"],
        }
        if inst["supports_tab"] and include_tab:
            tab = assign_guitar_tab(n["pitch"])
            if tab:
                item["tab_string"], item["tab_fret"] = tab
        notation_notes.append(item)

    return {
        "playback_notes": playback_notes,
        "notation_notes": notation_notes,
        "notation_key": notation_key,
        "instrument": inst,
        "pitch_mode": pitch_mode if inst["supports_transposition_toggle"] else "concert",
        "include_tab": bool(include_tab and inst["supports_tab"]),
        "adapted_out_of_range_count": adapted_count,
    }
