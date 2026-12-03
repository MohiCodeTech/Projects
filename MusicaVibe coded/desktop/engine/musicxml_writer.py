"""
MUSICA - MusicXML 3.1 Score Generator
Generates mathematically valid, readable MusicXML 3.1 scores supporting:
- True simultaneous chords (<chord/>)
- Accurate rests and dotted rhythmic values
- Piano Grand Staff (Treble + Bass)
- Instrument-specific clefs, octave shifts, transposition, and Guitar TAB
- Key signature accidentals for all 24 major/minor keys
"""

import math
import xml.etree.ElementTree as ET
from xml.dom import minidom

from .note_utils import (
    clamp_midi,
    get_key_fifths,
    is_valid_number,
    midi_to_step_alter_octave,
    normalize_key_name,
)
from .instruments import GUITAR_STANDARD_TUNING, get_instrument


# Standard MusicXML duration values (in 16th-note divisions where quarter = 4)
# Sorted descending for clean rhythmic decomposition
_STANDARD_DUR_PARTS = [
    (16, "whole", False),
    (12, "half", True),
    (8, "half", False),
    (6, "quarter", True),
    (4, "quarter", False),
    (3, "eighth", True),
    (2, "eighth", False),
    (1, "16th", False),
]


def decompose_divisions(total_divs):
    """
    Split any integer duration (1..16+) into standard MusicXML note/rest parts
    [(divs, type_str, is_dotted), ...].
    """
    rem = max(1, int(total_divs))
    parts = []
    while rem > 0:
        matched = False
        for d, t, dot in _STANDARD_DUR_PARTS:
            if d <= rem:
                parts.append((d, t, dot))
                rem -= d
                matched = True
                break
        if not matched:
            parts.append((1, "16th", False))
            rem -= 1
    return parts


def _emit_rest(m_elem, dur_divs, voice_num, staff_num):
    """Emit one or more valid <rest> elements totaling dur_divs."""
    for d, r_type, is_dot in decompose_divisions(dur_divs):
        rest_elem = ET.SubElement(m_elem, "note")
        ET.SubElement(rest_elem, "rest")
        ET.SubElement(rest_elem, "duration").text = str(d)
        ET.SubElement(rest_elem, "voice").text = str(voice_num)
        ET.SubElement(rest_elem, "type").text = r_type
        if is_dot:
            ET.SubElement(rest_elem, "dot")
        ET.SubElement(rest_elem, "staff").text = str(staff_num)


def _emit_chord_group(m_elem, notes_in_chord, dur_divs, voice_num, staff_num, key_name, is_tab=False):
    """
    Emit a simultaneous chord (or single note) into the measure, decomposing into
    tied segments if dur_divs is not a single standard rhythmic value (e.g. 5 or 7).
    """
    parts = decompose_divisions(dur_divs)
    num_parts = len(parts)

    for part_idx, (d, n_type, is_dot) in enumerate(parts):
        tie_start = part_idx < num_parts - 1
        tie_stop = part_idx > 0

        for note_idx, n in enumerate(notes_in_chord):
            pitch = clamp_midi(n.get("pitch"), min_midi=0, max_midi=127)
            if pitch is None:
                continue

            step, alter, oct_val = midi_to_step_alter_octave(pitch, key_name=key_name)
            note_elem = ET.SubElement(m_elem, "note")

            if note_idx > 0:
                ET.SubElement(note_elem, "chord")

            pitch_elem = ET.SubElement(note_elem, "pitch")
            ET.SubElement(pitch_elem, "step").text = step
            if alter != 0:
                ET.SubElement(pitch_elem, "alter").text = str(alter)
            ET.SubElement(pitch_elem, "octave").text = str(oct_val)

            ET.SubElement(note_elem, "duration").text = str(d)
            if tie_stop:
                ET.SubElement(note_elem, "tie", type="stop")
            if tie_start:
                ET.SubElement(note_elem, "tie", type="start")

            ET.SubElement(note_elem, "voice").text = str(voice_num)
            ET.SubElement(note_elem, "type").text = n_type
            if is_dot:
                ET.SubElement(note_elem, "dot")

            if not is_tab:
                if alter == 1 and part_idx == 0:
                    ET.SubElement(note_elem, "accidental").text = "sharp"
                elif alter == -1 and part_idx == 0:
                    ET.SubElement(note_elem, "accidental").text = "flat"

            ET.SubElement(note_elem, "staff").text = str(staff_num)

            notations_elem = None
            if tie_stop or tie_start:
                notations_elem = ET.SubElement(note_elem, "notations")
                if tie_stop:
                    ET.SubElement(notations_elem, "tied", type="stop")
                if tie_start:
                    ET.SubElement(notations_elem, "tied", type="start")

            if is_tab and n.get("tab_string") and n.get("tab_fret") is not None:
                if notations_elem is None:
                    notations_elem = ET.SubElement(note_elem, "notations")
                tech = ET.SubElement(notations_elem, "technical")
                ET.SubElement(tech, "string").text = str(int(n["tab_string"]))
                ET.SubElement(tech, "fret").text = str(int(n["tab_fret"]))


def _populate_staff_voice(m_elem, staff_notes, m_start_sec, quarter_seconds, divisions, measure_divisions, voice_num, staff_num, key_name, is_tab=False):
    """
    Fill one staff in one measure chronologically with rests and chords,
    ensuring exact total duration == measure_divisions.
    """
    if not staff_notes:
        _emit_rest(m_elem, measure_divisions, voice_num, staff_num)
        return

    # Bucket notes by quantized start division inside this measure [0 .. measure_divisions - 1]
    buckets = {}
    for n in staff_notes:
        rel_sec = max(0.0, float(n.get("start", 0.0)) - m_start_sec)
        start_div = int(round((rel_sec / quarter_seconds) * divisions))
        start_div = max(0, min(measure_divisions - 1, start_div))
        buckets.setdefault(start_div, []).append(n)

    sorted_onsets = sorted(buckets.keys())
    cursor = 0

    for idx, onset_div in enumerate(sorted_onsets):
        if onset_div < cursor:
            # Avoid negative backup inside single voice; snap to cursor if space left
            if cursor >= measure_divisions:
                break
            onset_div = cursor

        # Emit leading rest gap
        if onset_div > cursor:
            _emit_rest(m_elem, onset_div - cursor, voice_num, staff_num)
            cursor = onset_div

        chord_notes = sorted(buckets[onset_div], key=lambda x: int(x.get("pitch", 60)))
        # Deduplicate pitches at same onset
        seen_p = set()
        unique_chord = []
        for cn in chord_notes:
            p = int(cn.get("pitch", 60))
            if p not in seen_p:
                seen_p.add(p)
                unique_chord.append(cn)

        next_onset = sorted_onsets[idx + 1] if idx + 1 < len(sorted_onsets) else measure_divisions
        max_avail = max(1, min(measure_divisions - cursor, next_onset - cursor))

        # Representative duration for the chord
        raw_dur_sec = max(float(cn.get("duration", 0.25)) for cn in unique_chord)
        desired_divs = max(1, int(round((raw_dur_sec / quarter_seconds) * divisions)))
        actual_divs = min(max_avail, desired_divs)
        actual_divs = max(1, actual_divs)

        _emit_chord_group(m_elem, unique_chord, actual_divs, voice_num, staff_num, key_name, is_tab=is_tab)
        cursor += actual_divs

        if cursor >= measure_divisions:
            break

    # Trailing rest to complete the measure
    if cursor < measure_divisions:
        _emit_rest(m_elem, measure_divisions - cursor, voice_num, staff_num)


def create_musicxml(
    notes,
    tempo_bpm=120.0,
    key_name="C Major",
    time_signature=(4, 4),
    output_path=None,
    title="Transcribed Score",
    instrument_id="piano",
    pitch_mode="written",
    include_tab=False,
):
    """
    Create a valid MusicXML 3.1 document from notes, supporting Grand Staff Piano,
    single-staff instruments, transposing instruments, and Guitar TAB.
    """
    inst = get_instrument(instrument_id)
    key_name = normalize_key_name(key_name)
    tempo_bpm = float(tempo_bpm) if is_valid_number(tempo_bpm) else 120.0
    tempo_bpm = max(20.0, min(300.0, tempo_bpm))

    num, den = time_signature
    divisions = 4  # 4 divisions per quarter note = 16th-note resolution
    quarter_seconds = 60.0 / tempo_bpm
    measure_duration_sec = (num * (4.0 / den)) * quarter_seconds
    measure_divisions = int(round(num * (4.0 / den) * divisions))

    valid_notes = []
    for n in notes or []:
        p = clamp_midi(n.get("pitch"), min_midi=0, max_midi=127)
        if p is None or not is_valid_number(n.get("start")) or not is_valid_number(n.get("duration")):
            continue
        item = dict(n)
        item["pitch"] = p
        item["start"] = max(0.0, float(n["start"]))
        item["duration"] = max(0.05, float(n["duration"]))
        valid_notes.append(item)

    valid_notes.sort(key=lambda x: (x["start"], x["pitch"]))

    if valid_notes:
        max_time = max(n["start"] + n["duration"] for n in valid_notes)
    else:
        max_time = measure_duration_sec

    total_measures = max(1, int(math.ceil(max_time / measure_duration_sec)))

    # Root element
    score = ET.Element("score-partwise", version="3.1")
    work = ET.SubElement(score, "work")
    ET.SubElement(work, "work-title").text = title or f"Transcribed {inst['name']} Score"

    ident = ET.SubElement(score, "identification")
    creator = ET.SubElement(ident, "creator", type="composer")
    creator.text = "MUSICA 2.0"

    part_list = ET.SubElement(score, "part-list")
    score_part = ET.SubElement(part_list, "score-part", id="P1")
    ET.SubElement(score_part, "part-name").text = inst["name"]

    part = ET.SubElement(score, "part", id="P1")

    # Bucket notes into measures by start time
    measure_notes = [[] for _ in range(total_measures)]
    for n in valid_notes:
        m_idx = int(n["start"] // measure_duration_sec)
        m_idx = max(0, min(total_measures - 1, m_idx))
        measure_notes[m_idx].append(n)

    fifths = get_key_fifths(key_name)
    is_guitar_tab = (inst["id"] == "guitar" and bool(include_tab))
    num_staves = 2 if (inst["staves"] == 2 or is_guitar_tab) else 1

    for m_num in range(1, total_measures + 1):
        m_elem = ET.SubElement(part, "measure", number=str(m_num))

        if m_num == 1:
            attrs = ET.SubElement(m_elem, "attributes")
            ET.SubElement(attrs, "divisions").text = str(divisions)

            key_el = ET.SubElement(attrs, "key")
            ET.SubElement(key_el, "fifths").text = str(fifths)
            ET.SubElement(key_el, "mode").text = "minor" if "Minor" in key_name else "major"

            time_el = ET.SubElement(attrs, "time")
            ET.SubElement(time_el, "beats").text = str(num)
            ET.SubElement(time_el, "beat-type").text = str(den)

            if num_staves > 1:
                ET.SubElement(attrs, "staves").text = str(num_staves)

            # Clefs
            if inst["staves"] == 2:
                c1 = ET.SubElement(attrs, "clef", number="1")
                ET.SubElement(c1, "sign").text = "G"
                ET.SubElement(c1, "line").text = "2"

                c2 = ET.SubElement(attrs, "clef", number="2")
                ET.SubElement(c2, "sign").text = "F"
                ET.SubElement(c2, "line").text = "4"
            elif is_guitar_tab:
                c1 = ET.SubElement(attrs, "clef", number="1")
                ET.SubElement(c1, "sign").text = "G"
                ET.SubElement(c1, "line").text = "2"
                ET.SubElement(c1, "clef-octave-change").text = "-1"

                c2 = ET.SubElement(attrs, "clef", number="2")
                ET.SubElement(c2, "sign").text = "TAB"
                ET.SubElement(c2, "line").text = "5"

                sd = ET.SubElement(attrs, "staff-details", number="2")
                ET.SubElement(sd, "staff-lines").text = "6"
                # MusicXML staff-tuning line 1 = lowest string (E2) .. line 6 = highest (E4)
                for line_idx, open_midi in enumerate([40, 45, 50, 55, 59, 64], start=1):
                    st_el = ET.SubElement(sd, "staff-tuning", line=str(line_idx))
                    step, alter, oct_v = midi_to_step_alter_octave(open_midi, "C Major")
                    ET.SubElement(st_el, "tuning-step").text = step
                    if alter != 0:
                        ET.SubElement(st_el, "tuning-alter").text = str(alter)
                    ET.SubElement(st_el, "tuning-octave").text = str(oct_v)
            else:
                clef_spec = inst["clefs"][0]
                c1 = ET.SubElement(attrs, "clef", number="1")
                ET.SubElement(c1, "sign").text = clef_spec["sign"]
                ET.SubElement(c1, "line").text = str(clef_spec["line"])
                if clef_spec.get("octave_change"):
                    ET.SubElement(c1, "clef-octave-change").text = str(clef_spec["octave_change"])

            # Written pitch transposition metadata for transposing instruments
            if inst["supports_transposition_toggle"] and pitch_mode == "written":
                tr = ET.SubElement(attrs, "transpose")
                ET.SubElement(tr, "diatonic").text = str(-inst["transposition_diatonic"])
                ET.SubElement(tr, "chromatic").text = str(-inst["transposition_semitones"])

            # Metronome marking
            direction = ET.SubElement(m_elem, "direction", placement="above")
            dir_type = ET.SubElement(direction, "direction-type")
            metronome = ET.SubElement(dir_type, "metronome")
            ET.SubElement(metronome, "beat-unit").text = "quarter"
            ET.SubElement(metronome, "per-minute").text = str(int(round(tempo_bpm)))
            ET.SubElement(direction, "sound", tempo=str(int(round(tempo_bpm))))

        m_start_sec = (m_num - 1) * measure_duration_sec
        curr_notes = measure_notes[m_num - 1]

        if inst["staves"] == 2:
            # Piano Grand Staff: split at Middle C (MIDI 60)
            s1_notes = [n for n in curr_notes if n["pitch"] >= 60]
            s2_notes = [n for n in curr_notes if n["pitch"] < 60]

            _populate_staff_voice(
                m_elem, s1_notes, m_start_sec, quarter_seconds, divisions, measure_divisions,
                voice_num=1, staff_num=1, key_name=key_name, is_tab=False
            )
            backup = ET.SubElement(m_elem, "backup")
            ET.SubElement(backup, "duration").text = str(measure_divisions)
            _populate_staff_voice(
                m_elem, s2_notes, m_start_sec, quarter_seconds, divisions, measure_divisions,
                voice_num=2, staff_num=2, key_name=key_name, is_tab=False
            )
        elif is_guitar_tab:
            # Staff 1: Standard notation, Staff 2: Guitar TAB
            _populate_staff_voice(
                m_elem, curr_notes, m_start_sec, quarter_seconds, divisions, measure_divisions,
                voice_num=1, staff_num=1, key_name=key_name, is_tab=False
            )
            backup = ET.SubElement(m_elem, "backup")
            ET.SubElement(backup, "duration").text = str(measure_divisions)
            _populate_staff_voice(
                m_elem, curr_notes, m_start_sec, quarter_seconds, divisions, measure_divisions,
                voice_num=2, staff_num=2, key_name=key_name, is_tab=True
            )
        else:
            # Single-staff instrument
            _populate_staff_voice(
                m_elem, curr_notes, m_start_sec, quarter_seconds, divisions, measure_divisions,
                voice_num=1, staff_num=1, key_name=key_name, is_tab=False
            )

    xml_str = ET.tostring(score, encoding="utf-8")
    parsed = minidom.parseString(xml_str)
    pretty_xml = parsed.toprettyxml(indent="  ", encoding="utf-8").decode("utf-8")

    if output_path:
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(pretty_xml)

    return pretty_xml
