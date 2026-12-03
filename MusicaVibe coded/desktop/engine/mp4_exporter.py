"""
MUSICA 2.0 - Local Piano Roll MP4 Video Exporter
Renders a smooth animated Piano Roll video using Pillow + NumPy and encodes
with local bundled FFmpeg (via imageio-ffmpeg) with synthesized or original audio.
"""

import os
import subprocess
import tempfile
import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw, ImageFont
import imageio_ffmpeg

from .note_utils import clamp_midi, is_valid_number, midi_to_note_name


def _synthesize_notes_to_wav(notes, duration, out_wav, sr=22050):
    """Render transcribed notes locally into a clean WAV audio track for MP4 muxing."""
    total_samples = max(sr, int(np.ceil((duration + 0.5) * sr)))
    mix = np.zeros(total_samples, dtype=np.float32)

    for n in notes or []:
        pitch = clamp_midi(n.get("pitch"), min_midi=21, max_midi=108)
        if pitch is None:
            continue
        start = max(0.0, float(n.get("start", 0.0))) if is_valid_number(n.get("start")) else 0.0
        dur = max(0.12, float(n.get("duration", 0.4))) if is_valid_number(n.get("duration")) else 0.4
        vel = float(n.get("velocity", 0.8)) if is_valid_number(n.get("velocity")) else 0.8
        vel = max(0.2, min(1.0, vel))

        freq = 440.0 * (2.0 ** ((pitch - 69) / 12.0))
        note_len = min(dur + 0.25, duration + 0.4 - start)
        if note_len <= 0.02:
            continue
        n_samples = int(note_len * sr)
        t = np.linspace(0.0, note_len, n_samples, endpoint=False, dtype=np.float32)
        sig = (
            1.0 * np.sin(2.0 * np.pi * freq * t)
            + 0.42 * np.sin(2.0 * np.pi * 2.0 * freq * t)
            + 0.18 * np.sin(2.0 * np.pi * 3.0 * freq * t)
        )
        att = max(1, int(0.01 * sr))
        env = np.exp(-2.8 * t / max(dur, 0.15))
        if len(env) > att:
            env[:att] = np.linspace(0.0, 1.0, att)
        tone = (sig * env * vel * 0.28).astype(np.float32)

        idx0 = int(start * sr)
        idx1 = min(total_samples, idx0 + len(tone))
        if idx1 > idx0:
            mix[idx0:idx1] += tone[: idx1 - idx0]

    peak = float(np.max(np.abs(mix))) if len(mix) > 0 else 1.0
    if peak > 0.9:
        mix = mix / peak * 0.88
    sf.write(out_wav, mix, sr)
    return out_wav


def _note_rgb(pitch):
    palette = [
        (139, 92, 246),   # C
        (168, 85, 247),   # C#
        (217, 70, 239),   # D
        (236, 72, 153),   # D#
        (244, 63, 94),    # E
        (249, 115, 22),   # F
        (245, 158, 11),   # F#
        (234, 179, 8),    # G
        (16, 185, 129),   # G#
        (20, 184, 166),   # A
        (6, 182, 212),    # A#
        (56, 189, 248),   # B
    ]
    return palette[pitch % 12]


def export_pianoroll_mp4(
    notes,
    output_path,
    duration=10.0,
    bpm=120.0,
    key_name="C Major",
    title="MUSICA Piano Roll",
    audio_path=None,
    use_original_audio=False,
    fps=24,
    width=1280,
    height=720,
):
    """
    Export an animated Piano Roll MP4 video locally using Pillow + bundled FFmpeg.
    """
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

    duration = max(1.0, float(duration or 10.0))
    bpm = max(20.0, float(bpm or 120.0))

    pitches = [int(n["pitch"]) for n in (notes or []) if clamp_midi(n.get("pitch")) is not None]
    min_pitch = max(21, min(pitches) - 2) if pitches else 48
    max_pitch = min(108, max(pitches) + 2) if pitches else 72
    if max_pitch - min_pitch < 16:
        mid = (min_pitch + max_pitch) // 2
        min_pitch = max(21, mid - 8)
        max_pitch = min(108, mid + 8)

    n_rows = (max_pitch - min_pitch) + 1
    header_h = 64
    key_w = 88
    roll_w = width - key_w
    roll_h = height - header_h
    row_h = roll_h / float(n_rows)
    pps = 160.0  # pixels per second
    playhead_screen_x = key_w + int(roll_w * 0.25)

    try:
        font_title = ImageFont.truetype("arial.ttf", 22)
        font_meta = ImageFont.truetype("arial.ttf", 14)
        font_key = ImageFont.truetype("arial.ttf", 10)
    except Exception:
        font_title = ImageFont.load_default()
        font_meta = ImageFont.load_default()
        font_key = ImageFont.load_default()

    # Pre-render static background grid + header base
    bg_img = Image.new("RGB", (width, height), (7, 9, 14))
    bg_draw = ImageDraw.Draw(bg_img)
    bg_draw.rectangle([0, 0, width, header_h], fill=(13, 17, 29))
    bg_draw.line([0, header_h - 1, width, header_h - 1], fill=(99, 102, 241), width=2)
    bg_draw.text((20, 12), (title or "MUSICA Piano Roll")[:52], fill=(248, 250, 252), font=font_title)
    bg_draw.text((20, 40), f"BPM: {bpm:.1f}   |   Key: {key_name}   |   MUSICA 2.0 Local Export", fill=(103, 232, 249), font=font_meta)

    for idx in range(n_rows):
        p = max_pitch - idx
        y0 = int(header_h + idx * row_h)
        y1 = int(header_h + (idx + 1) * row_h)
        is_black = (p % 12) in (1, 3, 6, 8, 10)
        bg_draw.rectangle([key_w, y0, width, y1], fill=(11, 15, 26) if is_black else (17, 23, 40))
        bg_draw.line([key_w, y1, width, y1], fill=(28, 36, 58), width=1)

    with tempfile.TemporaryDirectory() as tmpdir:
        if use_original_audio and audio_path and os.path.exists(audio_path):
            wav_in = audio_path
        else:
            wav_in = _synthesize_notes_to_wav(notes, duration, os.path.join(tmpdir, "synth_mix.wav"))

        cmd = [
            ffmpeg_exe,
            "-y",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-s", f"{width}x{height}",
            "-pix_fmt", "rgb24",
            "-r", str(fps),
            "-i", "-",
            "-i", wav_in,
            "-c:v", "libx264",
            "-preset", "ultrafast",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "160k",
            "-shortest",
            output_path,
        ]

        # Hide console window on Windows
        startupinfo = None
        if os.name == "nt":
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW

        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            startupinfo=startupinfo,
        )

        total_frames = max(1, int(np.ceil(duration * fps)))
        sec_per_beat = 60.0 / bpm
        measure_sec = sec_per_beat * 4.0

        try:
            for f_idx in range(total_frames):
                cur_t = f_idx / float(fps)
                frame = bg_img.copy()
                draw = ImageDraw.Draw(frame)

                # Visible time window around playhead
                t_left = cur_t - (playhead_screen_x - key_w) / pps
                t_right = cur_t + (width - playhead_screen_x) / pps

                # Draw vertical beat & measure grid lines
                first_beat = max(0, int(np.floor(t_left / sec_per_beat)))
                last_beat = int(np.ceil(t_right / sec_per_beat))
                for b_i in range(first_beat, last_beat + 1):
                    bt = b_i * sec_per_beat
                    bx = int(playhead_screen_x + (bt - cur_t) * pps)
                    if key_w <= bx < width:
                        is_measure = (b_i % 4 == 0)
                        draw.line(
                            [bx, header_h, bx, height],
                            fill=(139, 92, 246) if is_measure else (35, 44, 68),
                            width=2 if is_measure else 1,
                        )

                active_pitches = set()
                # Draw visible notes
                for n in notes or []:
                    ns = float(n.get("start", 0.0))
                    nd = float(n.get("duration", 0.25))
                    ne = ns + nd
                    if ne < t_left or ns > t_right:
                        continue
                    p = int(n["pitch"])
                    if p < min_pitch or p > max_pitch:
                        continue
                    row_i = max_pitch - p
                    y0 = int(header_h + row_i * row_h) + 1
                    y1 = max(y0 + 3, int(header_h + (row_i + 1) * row_h) - 1)
                    x0 = max(key_w, int(playhead_screen_x + (ns - cur_t) * pps))
                    x1 = min(width, max(x0 + 4, int(playhead_screen_x + (ne - cur_t) * pps)))

                    is_active = ns <= cur_t <= ne
                    if is_active:
                        active_pitches.add(p)
                        fill_c = (56, 189, 248)
                        outline_c = (255, 255, 255)
                    else:
                        fill_c = _note_rgb(p)
                        outline_c = (226, 232, 240)
                    draw.rectangle([x0, y0, x1, y1], fill=fill_c, outline=outline_c, width=1)

                # Draw piano keyboard sidebar with active key highlights
                for idx in range(n_rows):
                    p = max_pitch - idx
                    y0 = int(header_h + idx * row_h)
                    y1 = int(header_h + (idx + 1) * row_h)
                    is_black = (p % 12) in (1, 3, 6, 8, 10)
                    is_act = p in active_pitches
                    if is_act:
                        k_fill = (236, 72, 153)
                        t_fill = (255, 255, 255)
                    elif is_black:
                        k_fill = (15, 23, 42)
                        t_fill = (148, 163, 184)
                    else:
                        k_fill = (241, 245, 249)
                        t_fill = (51, 65, 85)
                    kw = int(key_w * 0.7) if is_black else key_w
                    draw.rectangle([0, y0, kw, y1], fill=k_fill, outline=(71, 85, 105), width=1)
                    if (not is_black or (p % 12 == 0)) and row_h >= 10:
                        lbl = midi_to_note_name(p, key_name=key_name) or ""
                        draw.text((4, y0 + 1), lbl, fill=t_fill, font=font_key)

                # Playhead line & time indicator
                draw.line([playhead_screen_x, header_h, playhead_screen_x, height], fill=(6, 182, 212), width=3)
                draw.text((width - 140, 22), f"{cur_t:05.2f}s / {duration:05.2f}s", fill=(248, 250, 252), font=font_meta)

                proc.stdin.write(frame.tobytes())

            proc.stdin.close()
            _, stderr_data = proc.communicate(timeout=120)
            if proc.returncode != 0:
                raise RuntimeError(f"FFmpeg error ({proc.returncode}): {stderr_data.decode(errors='ignore')[-400:]}")
        finally:
            if proc.poll() is None:
                proc.kill()

    return output_path
