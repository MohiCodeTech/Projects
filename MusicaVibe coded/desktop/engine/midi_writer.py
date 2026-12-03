"""
MUSICA - Standard MIDI File (SMF Format 0) Generator
Pure Python implementation with safe MIDI bounds and instrument program support.
"""

import struct
from .note_utils import clamp_midi, is_valid_number


def _write_var_len(val):
    """Encode a non-negative integer as a MIDI variable-length quantity."""
    val = max(0, int(val))
    buf = bytearray([val & 0x7F])
    val >>= 7
    while val > 0:
        buf.insert(0, 0x80 | (val & 0x7F))
        val >>= 7
    return bytes(buf)


def create_midi_file(
    notes,
    tempo_bpm=120.0,
    time_signature=(4, 4),
    output_path=None,
    gm_program=0,
    track_title="MUSICA Transcription",
):
    """
    Create a standard Format-0 MIDI file from canonical note dicts.
    """
    tempo_bpm = float(tempo_bpm) if is_valid_number(tempo_bpm) else 120.0
    tempo_bpm = max(20.0, min(300.0, tempo_bpm))
    ticks_per_beat = 480
    microsec_per_beat = int(round(60_000_000.0 / tempo_bpm))

    raw_events = []

    # Tempo meta-event at tick 0
    tempo_bytes = struct.pack(">I", microsec_per_beat)[1:]
    raw_events.append((0, 0, bytes([0xFF, 0x51, 0x03]) + tempo_bytes))

    # Time signature meta-event at tick 0
    num, den = time_signature
    den_pow = {1: 0, 2: 1, 4: 2, 8: 3, 16: 4}.get(int(den), 2)
    raw_events.append((0, 0, bytes([0xFF, 0x58, 0x04, int(num) & 0xFF, den_pow, 24, 8])))

    # Track name meta-event
    t_bytes = (track_title or "MUSICA").encode("ascii", errors="ignore")[:64]
    raw_events.append((0, 0, bytes([0xFF, 0x03, len(t_bytes)]) + t_bytes))

    # Program change (General MIDI 0-127)
    prog = max(0, min(127, int(gm_program)))
    raw_events.append((0, 0, bytes([0xC0, prog])))

    for note in notes or []:
        pitch = clamp_midi(note.get("pitch"), min_midi=0, max_midi=127)
        if pitch is None:
            continue

        start_sec = float(note.get("start", 0.0)) if is_valid_number(note.get("start")) else 0.0
        dur_sec = float(note.get("duration", 0.25)) if is_valid_number(note.get("duration")) else 0.25
        start_sec = max(0.0, start_sec)
        dur_sec = max(0.05, dur_sec)
        end_sec = start_sec + dur_sec

        vel = note.get("velocity", 85)
        if is_valid_number(vel):
            vel_f = float(vel)
            vel_i = int(round(vel_f * 127)) if vel_f <= 1.0 else int(round(vel_f))
        else:
            vel_i = 85
        vel_i = max(1, min(127, vel_i))

        start_tick = int(round((start_sec / 60.0) * tempo_bpm * ticks_per_beat))
        end_tick = int(round((end_sec / 60.0) * tempo_bpm * ticks_per_beat))
        if end_tick <= start_tick:
            end_tick = start_tick + int(ticks_per_beat / 4)

        raw_events.append((start_tick, 2, bytes([0x90, pitch, vel_i])))
        raw_events.append((end_tick, 1, bytes([0x80, pitch, 0x00])))

    raw_events.sort(key=lambda x: (x[0], x[1]))

    track_bytes = bytearray()
    last_tick = 0
    for tick, _, evt_bytes in raw_events:
        delta = max(0, tick - last_tick)
        track_bytes.extend(_write_var_len(delta))
        track_bytes.extend(evt_bytes)
        last_tick = tick

    # End of track
    track_bytes.extend(_write_var_len(0))
    track_bytes.extend(bytes([0xFF, 0x2F, 0x00]))

    header = struct.pack(">4sIHHH", b"MThd", 6, 0, 1, ticks_per_beat)
    track_chunk = struct.pack(">4sI", b"MTrk", len(track_bytes)) + bytes(track_bytes)
    midi_data = header + track_chunk

    if output_path:
        with open(output_path, "wb") as f:
            f.write(midi_data)

    return midi_data
