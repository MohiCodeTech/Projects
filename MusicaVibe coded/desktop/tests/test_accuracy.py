"""
MUSICA 2.0 - Transcription Accuracy, Reliability & Consistency Test Suite
Tests note pitch, onset, duration, BPM, key, noise resilience, long audio,
and edge-case note conversion (sharps, flats, Unicode accidentals, NaN).
"""

import os
import sys
import tempfile
import time
import numpy as np
import soundfile as sf

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from desktop.engine.note_utils import (
    clamp_midi,
    midi_to_note_name,
    note_name_to_midi,
    sanitize_notes,
)
from desktop.engine.transcriber import transcribe_audio


def _synth_piano_tone(freq, dur, sr=22050, vel=0.8):
    t = np.linspace(0, dur, int(sr * dur), endpoint=False, dtype=np.float32)
    sig = np.zeros_like(t)
    for mult, amp in [(1.0, 1.0), (2.0, 0.45), (3.0, 0.22), (4.0, 0.10)]:
        sig += amp * np.sin(2.0 * np.pi * freq * mult * t)
    att = max(1, int(0.01 * sr))
    env = np.exp(-3.0 * t / max(dur, 0.1))
    if len(env) > att:
        env[:att] = np.linspace(0.0, 1.0, att)
    return (sig * env * vel).astype(np.float32)


def _eval_notes(detected, expected, onset_tol=0.12, dur_tol=0.25):
    """Match detected notes against expected ground truth [(pitch, start, dur), ...]."""
    matched_pitches = 0
    matched_onsets = 0
    matched_durations = 0
    used = set()

    for exp_p, exp_s, exp_d in expected:
        best_idx = None
        best_err = 999.0
        for idx, dn in enumerate(detected):
            if idx in used:
                continue
            if dn["pitch"] == exp_p:
                err = abs(dn["start"] - exp_s)
                if err < best_err and err <= onset_tol:
                    best_err = err
                    best_idx = idx
        if best_idx is not None:
            used.add(best_idx)
            matched_pitches += 1
            matched_onsets += 1
            if abs(detected[best_idx]["duration"] - exp_d) <= dur_tol:
                matched_durations += 1

    n_exp = max(1, len(expected))
    n_det = max(1, len(detected))
    recall = matched_pitches / n_exp
    precision = matched_pitches / n_det
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    return {
        "expected": len(expected),
        "detected": len(detected),
        "matched": matched_pitches,
        "recall": round(recall * 100, 1),
        "precision": round(precision * 100, 1),
        "f1": round(f1 * 100, 1),
        "onset_acc": round((matched_onsets / n_exp) * 100, 1),
        "dur_acc": round((matched_durations / n_exp) * 100, 1),
    }


def run_all_tests():
    print("=" * 72)
    print("  MUSICA 2.0 TRANSCRIPTION ACCURACY & RELIABILITY BENCHMARK")
    print("=" * 72)

    # 1. Note conversion edge-case checks
    assert note_name_to_midi("A♯3") == 58, "Failed Unicode sharp A♯3"
    assert note_name_to_midi("Bb3") == 58, "Failed flat Bb3"
    assert note_name_to_midi("B♭4") == 70, "Failed Unicode flat B♭4"
    assert clamp_midi(float("nan")) is None, "NaN should return None"
    assert clamp_midi(None) is None, "None should return None"
    assert midi_to_note_name(58, "Bb Major") == "Bb3"
    assert midi_to_note_name(66, "G Major") == "F#4"
    sanitized = sanitize_notes([
        {"pitch": float("nan"), "start": 0.0, "duration": 0.5},
        {"pitch": 60, "start": 0.1, "duration": 0.4},
    ])
    assert len(sanitized) == 1 and sanitized[0]["pitch"] == 60
    print("[PASS] Note conversion & NaN/Unicode sharp-flat edge cases")

    sr = 22050
    with tempfile.TemporaryDirectory() as tmpdir:
        # 2. Simple Melody (C4 - E4 - G4 - C5 at 120 BPM, 0.5s each)
        mel_expected = [(60, 0.0, 0.48), (64, 0.5, 0.48), (67, 1.0, 0.48), (72, 1.5, 0.48)]
        y_mel = np.zeros(int(sr * 2.5), dtype=np.float32)
        for p, s, d in mel_expected:
            tone = _synth_piano_tone(440.0 * (2.0 ** ((p - 69) / 12.0)), d, sr)
            idx0 = int(s * sr)
            y_mel[idx0 : idx0 + len(tone)] += tone
        p_mel = os.path.join(tmpdir, "melody_120bpm.wav")
        sf.write(p_mel, y_mel, sr)

        res_mel_poly = transcribe_audio(p_mel, output_dir=tmpdir, mode="polyphonic", difficulty="hard")
        res_mel_mono = transcribe_audio(p_mel, output_dir=tmpdir, mode="melody", difficulty="hard")
        m_poly = _eval_notes(res_mel_poly["notes"], mel_expected)
        m_mono = _eval_notes(res_mel_mono["notes"], mel_expected)
        print(f"[TEST] Simple Melody (Poly): F1={m_poly['f1']}% Recall={m_poly['recall']}% Prec={m_poly['precision']}% BPM={res_mel_poly['bpm']} Time={res_mel_poly['processing_time']}s")
        print(f"[TEST] Simple Melody (Mono): F1={m_mono['f1']}% Recall={m_mono['recall']}% Prec={m_mono['precision']}% BPM={res_mel_mono['bpm']} Time={res_mel_mono['processing_time']}s")

        # 3. Repeated notes in Melody mode (E5 - E5 - E5 - D5 at 120 BPM)
        rep_expected = [(76, 0.0, 0.42), (76, 0.5, 0.42), (76, 1.0, 0.42), (74, 1.5, 0.42)]
        y_rep = np.zeros(int(sr * 2.5), dtype=np.float32)
        for p, s, d in rep_expected:
            tone = _synth_piano_tone(440.0 * (2.0 ** ((p - 69) / 12.0)), d, sr)
            idx0 = int(s * sr)
            y_rep[idx0 : idx0 + len(tone)] += tone
        p_rep = os.path.join(tmpdir, "repeated_melody.wav")
        sf.write(p_rep, y_rep, sr)
        res_rep = transcribe_audio(p_rep, output_dir=tmpdir, mode="melody", difficulty="hard")
        m_rep = _eval_notes(res_rep["notes"], rep_expected)
        print(f"[TEST] Repeated Notes (Mono): F1={m_rep['f1']}% Detected={m_rep['detected']}/{m_rep['expected']} Time={res_rep['processing_time']}s")

        # 4. Polyphonic Chords (sample_lofi_chords.wav: C-G-Am-F at 100 BPM)
        # Expected: C4/E4/G4 @0.0, G3/B3/D4 @1.2, A3/C4/E4 @2.4, F3/A3/C4 @3.6
        lofi_expected = [
            (60, 0.0, 1.14), (64, 0.0, 1.14), (67, 0.0, 1.14),
            (55, 1.2, 1.14), (59, 1.2, 1.14), (62, 1.2, 1.14),
            (57, 2.4, 1.14), (60, 2.4, 1.14), (64, 2.4, 1.14),
            (53, 3.6, 1.14), (57, 3.6, 1.14), (60, 3.6, 1.14),
        ]
        p_lofi = os.path.join(BASE_DIR, "static", "samples", "sample_lofi_chords.wav")
        res_lofi = transcribe_audio(p_lofi, output_dir=tmpdir, mode="polyphonic", difficulty="hard")
        m_lofi = _eval_notes(res_lofi["notes"], lofi_expected, onset_tol=0.15, dur_tol=0.45)
        print(f"[TEST] Polyphonic Chords (Lo-Fi, 100 BPM): F1={m_lofi['f1']}% Recall={m_lofi['recall']}% Prec={m_lofi['precision']}% BPM={res_lofi['bpm']} Key={res_lofi['key']}")

        # 5. Classical Fur Elise Sample (130 BPM, A Minor)
        p_fur = os.path.join(BASE_DIR, "static", "samples", "sample_classical_fur_elise.wav")
        res_fur = transcribe_audio(p_fur, output_dir=tmpdir, mode="polyphonic", difficulty="normal")
        print(f"[TEST] Classical Fur Elise: Notes={res_fur['notes_count']} BPM={res_fur['bpm']} Key={res_fur['key']} Time={res_fur['processing_time']}s")

        # 6. Noisy Recording (Simple Melody + Gaussian noise)
        rng = np.random.default_rng(42)
        y_noisy = y_mel + 0.04 * rng.standard_normal(len(y_mel), dtype=np.float32)
        p_noisy = os.path.join(tmpdir, "noisy_melody.wav")
        sf.write(p_noisy, y_noisy, sr)
        res_noisy = transcribe_audio(p_noisy, output_dir=tmpdir, mode="polyphonic", difficulty="normal")
        m_noisy = _eval_notes(res_noisy["notes"], mel_expected, onset_tol=0.15, dur_tol=0.35)
        print(f"[TEST] Noisy Audio: F1={m_noisy['f1']}% Recall={m_noisy['recall']}% Prec={m_noisy['precision']}% Time={res_noisy['processing_time']}s")

        # 7. Different Tempo (80 BPM & 150 BPM)
        for test_bpm in (80.0, 150.0):
            beat_s = 60.0 / test_bpm
            y_t = np.zeros(int(sr * (beat_s * 16 + 0.5)), dtype=np.float32)
            for idx_b in range(16):
                p = [60, 64, 67, 72][idx_b % 4]
                tone = _synth_piano_tone(440.0 * (2.0 ** ((p - 69) / 12.0)), beat_s * 0.85, sr)
                s_idx = int(idx_b * beat_s * sr)
                y_t[s_idx : s_idx + len(tone)] += tone
            p_t = os.path.join(tmpdir, f"tempo_{int(test_bpm)}.wav")
            sf.write(p_t, y_t, sr)
            res_t = transcribe_audio(p_t, output_dir=tmpdir, mode="polyphonic", difficulty="normal")
            print(f"[TEST] Tempo {test_bpm} BPM -> Detected {res_t['bpm']} BPM (Notes={res_t['notes_count']}, Time={res_t['processing_time']}s)")

        # 8. Long composition (32 seconds)
        beat_l = 0.5
        y_long = np.zeros(int(sr * 32.5), dtype=np.float32)
        scale = [60, 62, 64, 65, 67, 69, 71, 72]
        for idx_b in range(64):
            p = scale[idx_b % len(scale)]
            tone = _synth_piano_tone(440.0 * (2.0 ** ((p - 69) / 12.0)), 0.42, sr)
            s_idx = int(idx_b * beat_l * sr)
            y_long[s_idx : s_idx + len(tone)] += tone
        p_long = os.path.join(tmpdir, "long_32s.wav")
        sf.write(p_long, y_long, sr)
        t_start = time.perf_counter()
        res_long = transcribe_audio(p_long, output_dir=tmpdir, mode="polyphonic", difficulty="normal")
        print(f"[TEST] Long Composition (32.5s): Notes={res_long['notes_count']} BPM={res_long['bpm']} Time={round(time.perf_counter() - t_start, 2)}s")

        # 9. Empty / invalid file error handling
        p_empty = os.path.join(tmpdir, "empty.wav")
        sf.write(p_empty, np.zeros(100, dtype=np.float32), sr)
        try:
            transcribe_audio(p_empty, output_dir=tmpdir)
            assert False, "Expected ValueError for empty audio"
        except ValueError:
            print("[PASS] Empty/tiny audio safely raises handled ValueError")

        # 10. Original synthetic C-E-G check
        p_syn = os.path.join(BASE_DIR, "test_synthetic.wav")
        if os.path.exists(p_syn):
            res_syn = transcribe_audio(p_syn, output_dir=tmpdir, mode="polyphonic", difficulty="hard")
            syn_expected = [(60, 0.0, 1.0), (64, 1.0, 1.0), (67, 2.0, 1.0)]
            m_syn = _eval_notes(res_syn["notes"], syn_expected, onset_tol=0.15, dur_tol=0.3)
            print(f"[TEST] Synthetic C4-E4-G4: F1={m_syn['f1']}% Notes={[(n['name'], n['start'], n['duration']) for n in res_syn['notes']]}")


if __name__ == "__main__":
    run_all_tests()
