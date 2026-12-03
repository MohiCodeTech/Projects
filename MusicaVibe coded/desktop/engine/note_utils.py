"""
MUSICA - Robust Note, Pitch, and Key Signature Utilities
Uses integer MIDI pitch (0-127) as the canonical representation and handles
sharps (#, ♯), flats (b, ♭), enharmonic equivalents, and invalid values safely.
"""

import math
import re

SHARP_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
FLAT_NAMES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]

# Keys that conventionally use flat accidentals
FLAT_KEYS = {
    "F Major", "Bb Major", "Eb Major", "Ab Major", "Db Major", "Gb Major",
    "D Minor", "G Minor", "C Minor", "F Minor", "Bb Minor", "Eb Minor",
    "A# Major", "D# Major", "G# Major", "C# Major",
}

# Canonical key normalization so detect_key() and fifths_map always match
CANONICAL_KEY_MAP = {
    "C# Major": "Db Major",
    "D# Major": "Eb Major",
    "G# Major": "Ab Major",
    "A# Major": "Bb Major",
    "D# Minor": "Eb Minor",
    "A# Minor": "Bb Minor",
    "Gb Major": "F# Major",
}

# MusicXML fifths (-7..+7) for every canonical major and minor key
KEY_FIFTHS_MAP = {
    "C Major": 0, "A Minor": 0,
    "G Major": 1, "E Minor": 1,
    "D Major": 2, "B Minor": 2,
    "A Major": 3, "F# Minor": 3,
    "E Major": 4, "C# Minor": 4,
    "B Major": 5, "G# Minor": 5,
    "F# Major": 6, "D# Minor": 6,
    "Db Major": -5, "Bb Minor": -5,
    "Ab Major": -4, "F Minor": -4,
    "Eb Major": -3, "C Minor": -3,
    "Bb Major": -2, "G Minor": -2,
    "F Major": -1, "D Minor": -1,
    # Direct enharmonic fallbacks if unnormalized
    "C# Major": 7, "A# Minor": 7,
    "Gb Major": -6, "Eb Minor": -6,
    "G# Major": -4, "D# Major": -3, "A# Major": -2,
}

# Semitone offsets from C
_NOTE_BASE_MAP = {
    "C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11
}

_NOTE_REGEX = re.compile(r"^\s*([A-Ga-g])\s*([#♯b♭♮]*)\s*(-?\d+)\s*$")


def is_valid_number(val):
    """Return True if val is a finite number (not None, NaN, or Inf)."""
    if val is None or isinstance(val, bool):
        return False
    try:
        f = float(val)
        return math.isfinite(f)
    except (TypeError, ValueError):
        return False


def clamp_midi(pitch, min_midi=21, max_midi=108):
    """Safely convert any numeric pitch into a valid integer MIDI number [0..127]."""
    if not is_valid_number(pitch):
        return None
    p = int(round(float(pitch)))
    p = max(0, min(127, p))
    if min_midi is not None:
        p = max(min_midi, p)
    if max_midi is not None:
        p = min(max_midi, p)
    return p


def normalize_key_name(key_name):
    """Normalize key names (e.g., D# Major -> Eb Major) for consistent notation."""
    if not key_name or not isinstance(key_name, str):
        return "C Major"
    clean = key_name.strip().replace("♯", "#").replace("♭", "b")
    return CANONICAL_KEY_MAP.get(clean, clean)


def key_uses_flats(key_name):
    """Return True if the given key signature conventionally spells accidentals as flats."""
    norm = normalize_key_name(key_name)
    return norm in FLAT_KEYS


def get_key_fifths(key_name):
    """Return MusicXML fifths (-7..+7) for a musical key."""
    norm = normalize_key_name(key_name)
    return KEY_FIFTHS_MAP.get(norm, 0)


def midi_to_note_name(pitch, key_name="C Major"):
    """
    Convert an integer MIDI pitch to an ASCII note name (e.g., 60 -> 'C4', 70 -> 'Bb4' or 'A#4').
    Returns None if pitch is invalid / NaN.
    """
    p = clamp_midi(pitch, min_midi=0, max_midi=127)
    if p is None:
        return None
    octave = (p // 12) - 1
    semitone = p % 12
    names = FLAT_NAMES if key_uses_flats(key_name) else SHARP_NAMES
    return f"{names[semitone]}{octave}"


def note_name_to_midi(name):
    """
    Parse any note name (ASCII '#'/'b' or Unicode '♯'/'♭'/'♮', e.g., 'A♯3', 'Bb4', 'C#5')
    into an integer MIDI note number, or None if invalid.
    """
    if not name or not isinstance(name, str):
        return None
    m = _NOTE_REGEX.match(name)
    if not m:
        return None
    letter = m.group(1).upper()
    acc_str = m.group(2)
    octave = int(m.group(3))

    alter = 0
    for ch in acc_str:
        if ch in ("#", "♯"):
            alter += 1
        elif ch in ("b", "♭"):
            alter -= 1
    midi_val = (octave + 1) * 12 + _NOTE_BASE_MAP[letter] + alter
    return clamp_midi(midi_val, min_midi=0, max_midi=127)


def midi_to_step_alter_octave(pitch, key_name="C Major"):
    """
    Convert a MIDI pitch to (step, alter, octave) respecting key signature spelling.
    """
    p = clamp_midi(pitch, min_midi=0, max_midi=127)
    if p is None:
        p = 60
    octave = (p // 12) - 1
    semitone = p % 12

    if key_uses_flats(key_name):
        mapping = {
            0: ("C", 0), 1: ("D", -1), 2: ("D", 0), 3: ("E", -1),
            4: ("E", 0), 5: ("F", 0), 6: ("G", -1), 7: ("G", 0),
            8: ("A", -1), 9: ("A", 0), 10: ("B", -1), 11: ("B", 0),
        }
    else:
        mapping = {
            0: ("C", 0), 1: ("C", 1), 2: ("D", 0), 3: ("D", 1),
            4: ("E", 0), 5: ("F", 0), 6: ("F", 1), 7: ("G", 0),
            8: ("G", 1), 9: ("A", 0), 10: ("A", 1), 11: ("B", 0),
        }
    step, alter = mapping[semitone]
    return step, alter, octave


def sanitize_notes(notes, key_name="C Major"):
    """
    Validate and normalize a list of note dictionaries so invalid MIDI values,
    NaNs, negative timestamps, or missing names never propagate downstream.
    """
    cleaned = []
    for n in notes or []:
        if not isinstance(n, dict):
            continue
        p = clamp_midi(n.get("pitch"), min_midi=0, max_midi=127)
        if p is None and n.get("name"):
            p = note_name_to_midi(n.get("name"))
        if p is None:
            continue

        start = n.get("start", 0.0)
        dur = n.get("duration", 0.25)
        vel = n.get("velocity", 0.8)
        if not is_valid_number(start) or not is_valid_number(dur):
            continue
        start = max(0.0, float(start))
        dur = max(0.04, float(dur))
        vel = float(vel) if is_valid_number(vel) else 0.8
        vel = max(0.1, min(1.0, vel))

        cleaned.append({
            "pitch": p,
            "name": midi_to_note_name(p, key_name=key_name),
            "start": round(start, 3),
            "duration": round(dur, 3),
            "velocity": round(vel, 2),
        })

    cleaned.sort(key=lambda item: (item["start"], item["pitch"]))
    return cleaned
