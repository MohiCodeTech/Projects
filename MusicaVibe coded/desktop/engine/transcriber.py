"""
MUSICA 2.0 - Local Audio Analysis & Transcription Engine
Processes audio 100% locally with improved pitch, onset, duration, BPM, and key accuracy,
stage-by-stage progress reporting, safe cancellation, and low memory footprint.
"""

import gc
import os
import time
import numpy as np
import librosa
import soundfile as sf

from .note_utils import (
    clamp_midi,
    midi_to_note_name,
    normalize_key_name,
    sanitize_notes,
)
from .midi_writer import create_midi_file
from .musicxml_writer import create_musicxml
from .difficulty import apply_difficulty_settings
from .instruments import adapt_notes_for_instrument

MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88], dtype=np.float32)
MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17], dtype=np.float32)
PITCH_CLASSES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


class TranscriptionCancelledError(Exception):
    """Raised when the user safely cancels an active transcription."""


def _check_cancel(cancel_event):
    if cancel_event is not None and cancel_event.is_set():
        raise TranscriptionCancelledError("Transcription cancelled by user.")


def _report(progress_callback, stage, label, detail, ratio):
    if progress_callback:
        progress_callback(stage, label, detail, ratio)


def load_audio_mono(audio_path, target_sr=22050):
    """
    Load audio efficiently as float32 mono at target_sr.
    Uses soundfile fast path for WAV/FLAC/OGG and librosa/audioread fallback for MP3/M4A/AAC.
    """
    ext = os.path.splitext(audio_path)[1].lower()
    if ext in (".wav", ".flac", ".ogg", ".aiff", ".aif"):
        try:
            data, orig_sr = sf.read(audio_path, dtype="float32", always_2d=False)
            if data.ndim > 1:
                data = np.mean(data, axis=1, dtype=np.float32)
            if orig_sr != target_sr and len(data) > 0:
                data = librosa.resample(data, orig_sr=orig_sr, target_sr=target_sr)
            return np.asarray(data, dtype=np.float32), target_sr
        except Exception:
            pass
    y, sr = librosa.load(audio_path, sr=target_sr, mono=True, dtype=np.float32)
    return np.asarray(y, dtype=np.float32), sr


def detect_key(y, sr):
    """Detect musical key and mode (Major/Minor) via Krumhansl-Kessler chroma correlation."""
    try:
        chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
        chroma_avg = np.mean(chroma, axis=1)
        norm = np.linalg.norm(chroma_avg)
        if norm > 0:
            chroma_avg = chroma_avg / norm

        maj_prof = MAJOR_PROFILE / np.linalg.norm(MAJOR_PROFILE)
        min_prof = MINOR_PROFILE / np.linalg.norm(MINOR_PROFILE)

        best_score = -999.0
        best_key = "C Major"

        for i in range(12):
            rotated = np.roll(chroma_avg, -i)
            maj_score = float(np.dot(rotated, maj_prof))
            if maj_score > best_score:
                best_score = maj_score
                best_key = f"{PITCH_CLASSES[i]} Major"

            min_score = float(np.dot(rotated, min_prof))
            if min_score > best_score:
                best_score = min_score
                best_key = f"{PITCH_CLASSES[i]} Minor"

        return normalize_key_name(best_key)
    except Exception:
        return "C Major"


def detect_bpm_and_beats(y, sr, hop_length=512):
    """
    Detect tempo (BPM) and beat timestamps reliably across short and long compositions.
    """
    onset_env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop_length, aggregate=np.median)
    tempo, beat_frames = librosa.beat.beat_track(
        onset_envelope=onset_env, sr=sr, hop_length=hop_length, trim=False
    )

    if hasattr(tempo, "__len__"):
        bpm = float(tempo[0]) if len(tempo) > 0 else 120.0
    else:
        bpm = float(tempo)

    if not np.isfinite(bpm) or bpm <= 0:
        bpm = 120.0

    # Normalize extreme octave errors into sensible musical bounds [50, 195]
    while bpm < 50.0:
        bpm *= 2.0
    while bpm > 195.0:
        bpm /= 2.0

    bpm = round(bpm, 1)
    beat_times = librosa.frames_to_time(beat_frames, sr=sr, hop_length=hop_length).tolist()
    return bpm, [round(float(bt), 3) for bt in beat_times], onset_env


def _median_filter_valid(arr, window=5):
    """Median smooth valid (non-NaN) pitch frames without smearing silence."""
    out = arr.copy()
    half = window // 2
    n = len(arr)
    for i in range(n):
        if np.isnan(arr[i]):
            continue
        s = max(0, i - half)
        e = min(n, i + half + 1)
        vals = arr[s:e]
        valid = vals[~np.isnan(vals)]
        if len(valid) >= 3:
            out[i] = float(np.median(valid))
    return out


def _detect_melody_notes(y_harm, onset_env, sr, hop_length, min_note_dur, sensitivity, key_name, cancel_event):
    """Monophonic pYIN pitch detection with median smoothing and onset re-articulation splitting."""
    _check_cancel(cancel_event)
    f0, voiced_flag, voiced_probs = librosa.pyin(
        y_harm,
        fmin=librosa.note_to_hz("C2"),
        fmax=librosa.note_to_hz("C7"),
        sr=sr,
        frame_length=2048,
        hop_length=hop_length,
        fill_na=np.nan,
    )
    _check_cancel(cancel_event)

    times = librosa.times_like(f0, sr=sr, hop_length=hop_length)
    prob_thresh = max(0.15, min(0.75, 0.60 - (sensitivity - 0.5) * 0.45))

    midi_frames = np.full(len(f0), np.nan, dtype=np.float32)
    valid_mask = voiced_flag & ~np.isnan(f0) & (f0 > 0) & (voiced_probs >= prob_thresh)
    if np.any(valid_mask):
        midi_frames[valid_mask] = np.rint(librosa.hz_to_midi(f0[valid_mask]))

    smoothed = _median_filter_valid(midi_frames, window=5)

    # Detect strong re-attacks so repeated identical notes aren't glued together
    onset_frames = set(
        librosa.onset.onset_detect(
            onset_envelope=onset_env,
            sr=sr,
            hop_length=hop_length,
            backtrack=False,
            delta=max(0.08, 0.25 - sensitivity * 0.15),
            wait=max(3, int(round(min_note_dur * sr / hop_length))),
        ).tolist()
    )

    notes = []
    current_pitch = None
    start_time = 0.0
    start_idx = 0

    for idx, (t, m_val) in enumerate(zip(times, smoothed)):
        if not np.isnan(m_val):
            midi_p = clamp_midi(m_val, min_midi=24, max_midi=108)
            if midi_p is None:
                continue

            is_reattack = (idx in onset_frames) and (current_pitch == midi_p) and ((t - start_time) >= min_note_dur)
            if current_pitch is None:
                current_pitch = midi_p
                start_time = float(t)
                start_idx = idx
            elif current_pitch != midi_p or is_reattack:
                dur = float(t - start_time)
                if dur >= min_note_dur:
                    prob_slice = voiced_probs[start_idx:idx]
                    avg_prob = float(np.mean(prob_slice)) if len(prob_slice) else 0.85
                    notes.append({
                        "pitch": current_pitch,
                        "name": midi_to_note_name(current_pitch, key_name=key_name),
                        "start": round(start_time, 3),
                        "duration": round(dur, 3),
                        "velocity": round(max(0.5, min(1.0, 0.65 + avg_prob * 0.3)), 2),
                    })
                current_pitch = midi_p
                start_time = float(t)
                start_idx = idx
        else:
            if current_pitch is not None:
                dur = float(t - start_time)
                if dur >= min_note_dur:
                    prob_slice = voiced_probs[start_idx:idx]
                    avg_prob = float(np.mean(prob_slice)) if len(prob_slice) else 0.85
                    notes.append({
                        "pitch": current_pitch,
                        "name": midi_to_note_name(current_pitch, key_name=key_name),
                        "start": round(start_time, 3),
                        "duration": round(dur, 3),
                        "velocity": round(max(0.5, min(1.0, 0.65 + avg_prob * 0.3)), 2),
                    })
                current_pitch = None

    if current_pitch is not None and len(times) > 0:
        dur = float(times[-1] - start_time)
        if dur >= min_note_dur:
            notes.append({
                "pitch": current_pitch,
                "name": midi_to_note_name(current_pitch, key_name=key_name),
                "start": round(start_time, 3),
                "duration": round(dur, 3),
                "velocity": 0.85,
            })

    return notes


def _detect_polyphonic_notes(y_harm, y_full, onset_env, sr, hop_length, min_note_dur, max_polyphony, sensitivity, key_name, cancel_event):
    """
    Improved Polyphonic CQT + Transient-Aware Onset + Harmonic Suppression + Decay Tracking.
    Eliminates previous-note carryover ghosts and suppresses harmonic overtones.
    """
    _check_cancel(cancel_event)
    fmin = librosa.note_to_hz("C2")
    n_bins = 64  # C2 (MIDI 36) .. D#7 (MIDI 99)
    base_midi = 36

    C = np.abs(
        librosa.cqt(
            y_harm,
            sr=sr,
            hop_length=hop_length,
            fmin=fmin,
            n_bins=n_bins,
            bins_per_octave=12,
        )
    ).astype(np.float32)
    _check_cancel(cancel_event)

    total_frames = C.shape[1]
    if total_frames < 2:
        return []

    # Noise floor subtraction per frequency bin to suppress ambient noise & hum
    bin_noise = np.percentile(C, 20, axis=1, keepdims=True)
    C_clean = np.maximum(0.0, C - bin_noise * 0.85)

    # Detect crisp onset frames WITHOUT backtracking into previous notes
    delta_val = max(0.06, 0.22 - sensitivity * 0.14)
    wait_frames = max(2, int(round(min_note_dur * sr / hop_length)))
    onset_frames = librosa.onset.onset_detect(
        onset_envelope=onset_env,
        sr=sr,
        hop_length=hop_length,
        backtrack=False,
        pre_max=2,
        post_max=2,
        pre_avg=3,
        post_avg=4,
        delta=delta_val,
        wait=wait_frames,
    )

    # Include frame 0 if audio begins immediately with audible energy
    rms = librosa.feature.rms(y=y_full, hop_length=hop_length)[0]
    rms_max = float(np.max(rms)) if len(rms) > 0 else 1.0
    onset_list = list(onset_frames)
    if len(rms) > 2 and np.max(rms[:3]) > rms_max * 0.08:
        onset_list = [0] + onset_list
    all_onsets = sorted(set([f for f in onset_list if 0 <= f < total_frames - 1] + [total_frames - 1]))

    global_median = float(np.median(C_clean))
    global_max = float(np.max(C_clean)) if float(np.max(C_clean)) > 0 else 1.0

    # Sensitivity scales threshold: higher sensitivity -> lower threshold
    sens_scale = max(0.45, 1.45 - sensitivity)
    threshold = max(global_median * (2.6 * sens_scale), global_max * (0.11 * sens_scale))

    # Harmonic suppression ratios by semitone interval above fundamental
    harmonic_ratios = {
        12: 0.72,  # 2nd harmonic (octave)
        19: 0.50,  # 3rd harmonic (octave + fifth)
        24: 0.40,  # 4th harmonic (2 octaves)
        28: 0.32,  # 5th harmonic (2 octaves + maj 3rd)
        31: 0.28,  # 6th harmonic (2 octaves + fifth)
        36: 0.25,  # 8th harmonic (3 octaves)
    }

    notes = []

    for idx in range(len(all_onsets) - 1):
        if idx % 20 == 0:
            _check_cancel(cancel_event)

        f_start = all_onsets[idx]
        f_end = all_onsets[idx + 1]
        if f_end <= f_start:
            continue

        t_start = float(librosa.frames_to_time(f_start, sr=sr, hop_length=hop_length))
        t_max_end = float(librosa.frames_to_time(f_end, sr=sr, hop_length=hop_length))
        if (t_max_end - t_start) < min_note_dur:
            continue

        # Skip initial 1-frame attack/bleed when segment is >= 4 frames so previous note tail doesn't leak in
        seg_start = f_start + 1 if (f_end - f_start) >= 4 else f_start
        seg_end = min(seg_start + 5, f_end)
        segment = C_clean[:, seg_start:seg_end]
        if segment.shape[1] == 0:
            continue
        spectrum = np.mean(segment, axis=1)
        seg_max = float(np.max(spectrum))
        if seg_max < threshold:
            continue

        # Local peak extraction with relative prominence check
        local_thresh = max(threshold, seg_max * (0.24 * sens_scale))
        peaks = []
        for b in range(1, n_bins - 1):
            val = float(spectrum[b])
            if val > local_thresh and val >= float(spectrum[b - 1]) and val > float(spectrum[b + 1]):
                peaks.append((b, val))

        # Also check boundary bins 0 and n_bins - 1
        if float(spectrum[0]) > local_thresh and float(spectrum[0]) > float(spectrum[1]):
            peaks.append((0, float(spectrum[0])))

        # Sort by pitch ascending so fundamentals are evaluated before higher overtones
        #Wait: sort by energy descending first, then suppress overtones of stronger lower fundamentals
        peaks.sort(key=lambda x: x[1], reverse=True)

        accepted = []
        for b, mag in peaks:
            is_harmonic = False
            for fb, fmag in accepted:
                diff = b - fb
                if diff in harmonic_ratios and mag < fmag * harmonic_ratios[diff]:
                    is_harmonic = True
                    break
            if not is_harmonic:
                accepted.append((b, mag))
            if len(accepted) >= max_polyphony:
                break

        # Track actual sustain/decay duration per accepted pitch so rests are preserved
        for b, mag in accepted:
            midi_pitch = base_midi + b
            decay_thresh = max(threshold * 0.55, mag * 0.22)
            active_end = f_start + 1
            silent_streak = 0
            for f in range(seg_start, f_end):
                if float(C_clean[b, f]) >= decay_thresh:
                    active_end = f + 1
                    silent_streak = 0
                else:
                    silent_streak += 1
                    if silent_streak >= 2:
                        break

            t_end = float(librosa.frames_to_time(min(active_end, f_end), sr=sr, hop_length=hop_length))
            dur = t_end - t_start
            if dur < min_note_dur:
                continue

            rel_vel = float(min(1.0, max(0.35, mag / global_max)))
            notes.append({
                "pitch": int(midi_pitch),
                "name": midi_to_note_name(int(midi_pitch), key_name=key_name),
                "start": round(t_start, 3),
                "duration": round(dur, 3),
                "velocity": round(rel_vel, 2),
            })

    del C, C_clean
    return notes


def transcribe_audio(
    audio_path,
    output_dir=None,
    min_note_dur=0.07,
    max_polyphony=6,
    mode="polyphonic",
    difficulty="normal",
    instrument_id="piano",
    pitch_mode="written",
    include_tab=False,
    sensitivity=0.55,
    note_density=None,
    rhythmic_grid=None,
    simplification_strength=None,
    title=None,
    progress_callback=None,
    cancel_event=None,
):
    """
    Complete local transcription pipeline returning raw_notes (immutable baseline)
    as well as difficulty/instrument-adapted playback_notes, notation_notes, MIDI, and MusicXML.
    """
    t0 = time.perf_counter()
    if not output_dir:
        output_dir = os.path.dirname(os.path.abspath(audio_path))
    os.makedirs(output_dir, exist_ok=True)

    # Stage 1: Loading audio
    _report(progress_callback, "loading", "Loading audio", "Decoding audio file locally...", 0.1)
    _check_cancel(cancel_event)
    y, sr = load_audio_mono(audio_path, target_sr=22050)
    duration = float(librosa.get_duration(y=y, sr=sr))
    if duration <= 0.05 or len(y) == 0:
        raise ValueError("Audio file is empty or unreadable.")

    # Stage 2: Audio analysis (HPSS separation for cleaner harmonic pitch/key detection)
    _report(progress_callback, "analysis", "Audio analysis", "Separating harmonic and percussive components...", 0.25)
    _check_cancel(cancel_event)
    y_harm, _ = librosa.effects.hpss(y, margin=2.0)

    # Stage 3: BPM & Key detection
    _report(progress_callback, "bpm", "BPM & key analysis", "Detecting tempo, beat grid, and musical key...", 0.42)
    _check_cancel(cancel_event)
    hop_length = 512
    bpm, beat_times, onset_env = detect_bpm_and_beats(y, sr, hop_length=hop_length)
    key_name = detect_key(y_harm, sr)

    # Stage 4: Note detection
    _report(progress_callback, "notes", "Note detection", f"Extracting notes ({mode} mode)...", 0.65)
    _check_cancel(cancel_event)
    sensitivity = max(0.1, min(1.0, float(sensitivity)))

    if mode == "melody":
        raw_notes = _detect_melody_notes(
            y_harm, onset_env, sr, hop_length, min_note_dur, sensitivity, key_name, cancel_event
        )
    else:
        raw_notes = _detect_polyphonic_notes(
            y_harm, y, onset_env, sr, hop_length, min_note_dur, max_polyphony, sensitivity, key_name, cancel_event
        )

    # Release large waveform arrays promptly
    del y, y_harm, onset_env
    gc.collect()

    raw_notes = sanitize_notes(raw_notes, key_name=key_name)

    # Deduplicate near-identical simultaneous starts
    dedup_raw = []
    for n in raw_notes:
        if dedup_raw:
            prev = dedup_raw[-1]
            if prev["pitch"] == n["pitch"] and abs(prev["start"] - n["start"]) < 0.045:
                prev["duration"] = round(max(prev["duration"], n["start"] + n["duration"] - prev["start"]), 3)
                prev["velocity"] = round(max(prev["velocity"], n["velocity"]), 2)
                continue
        dedup_raw.append(n)
    raw_notes = dedup_raw

    # Stage 5: Music sheet generation (apply difficulty + instrument adaptation)
    _report(progress_callback, "sheet", "Music sheet generation", "Formatting notation, difficulty, and instrument clefs...", 0.82)
    _check_cancel(cancel_event)

    display_title = title or os.path.splitext(os.path.basename(audio_path))[0]
    rendered = render_score_from_raw(
        raw_notes=raw_notes,
        tempo_bpm=bpm,
        key_name=key_name,
        output_dir=output_dir,
        base_name=os.path.splitext(os.path.basename(audio_path))[0],
        title=display_title,
        difficulty=difficulty,
        instrument_id=instrument_id,
        pitch_mode=pitch_mode,
        include_tab=include_tab,
        note_density=note_density,
        rhythmic_grid=rhythmic_grid,
        simplification_strength=simplification_strength,
    )

    # Stage 6: Piano roll generation & Finalizing
    _report(progress_callback, "pianoroll", "Piano roll generation", "Synchronizing piano roll and playback events...", 0.94)
    _check_cancel(cancel_event)

    elapsed = round(time.perf_counter() - t0, 2)
    _report(progress_callback, "done", "Finalizing transcription", f"Completed in {elapsed}s", 1.0)

    return {
        "bpm": bpm,
        "tempo": bpm,
        "key": key_name,
        "notation_key": rendered["notation_key"],
        "duration": round(duration, 2),
        "beat_times": beat_times,
        "mode": mode,
        "difficulty": difficulty,
        "instrument_id": instrument_id,
        "instrument": rendered["instrument"],
        "pitch_mode": rendered["pitch_mode"],
        "include_tab": rendered["include_tab"],
        "adapted_out_of_range_count": rendered["adapted_out_of_range_count"],
        "raw_notes": raw_notes,
        "notes_count": len(rendered["playback_notes"]),
        "notes": rendered["playback_notes"],
        "notation_notes": rendered["notation_notes"],
        "musicxml_content": rendered["musicxml_content"],
        "midi_file": rendered["midi_file"],
        "musicxml_file": rendered["musicxml_file"],
        "audio_file": os.path.basename(audio_path),
        "processing_time": elapsed,
    }


def render_score_from_raw(
    raw_notes,
    tempo_bpm,
    key_name,
    output_dir,
    base_name,
    title="Transcribed Score",
    difficulty="normal",
    instrument_id="piano",
    pitch_mode="written",
    include_tab=False,
    note_density=None,
    rhythmic_grid=None,
    simplification_strength=None,
):
    """
    Re-generate difficulty-filtered and instrument-adapted notes, MIDI, and MusicXML
    instantly from preserved raw_notes without re-running audio DSP.
    """
    os.makedirs(output_dir, exist_ok=True)
    diff_notes = apply_difficulty_settings(
        raw_notes,
        tempo_bpm=tempo_bpm,
        key_name=key_name,
        difficulty=difficulty,
        note_density=note_density,
        rhythmic_grid=rhythmic_grid,
        simplification_strength=simplification_strength,
    )

    adapted = adapt_notes_for_instrument(
        diff_notes,
        instrument_id=instrument_id,
        key_name=key_name,
        pitch_mode=pitch_mode,
        include_tab=include_tab,
    )

    playback_notes = adapted["playback_notes"]
    notation_notes = adapted["notation_notes"]
    notation_key = adapted["notation_key"]
    inst = adapted["instrument"]

    midi_filename = f"{base_name}_transcribed.mid"
    musicxml_filename = f"{base_name}_sheet.musicxml"
    midi_path = os.path.join(output_dir, midi_filename)
    musicxml_path = os.path.join(output_dir, musicxml_filename)

    create_midi_file(
        playback_notes,
        tempo_bpm=tempo_bpm,
        time_signature=(4, 4),
        output_path=midi_path,
        gm_program=inst["gm_program"],
        track_title=title,
    )

    xml_str = create_musicxml(
        notation_notes,
        tempo_bpm=tempo_bpm,
        key_name=notation_key,
        time_signature=(4, 4),
        output_path=musicxml_path,
        title=title,
        instrument_id=inst["id"],
        pitch_mode=adapted["pitch_mode"],
        include_tab=adapted["include_tab"],
    )

    return {
        "playback_notes": playback_notes,
        "notation_notes": notation_notes,
        "notation_key": notation_key,
        "instrument": inst,
        "pitch_mode": adapted["pitch_mode"],
        "include_tab": adapted["include_tab"],
        "adapted_out_of_range_count": adapted["adapted_out_of_range_count"],
        "musicxml_content": xml_str,
        "midi_file": midi_filename,
        "musicxml_file": musicxml_filename,
    }
