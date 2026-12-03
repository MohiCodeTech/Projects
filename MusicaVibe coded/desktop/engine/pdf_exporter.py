"""
MUSICA 2.0 - Local Vector PDF Sheet Music Exporter
Generates multi-page, printable vector PDF musical notation documents using ReportLab.
Never uses screenshots — draws crisp vector staves, clefs, key/time signatures,
bar lines, chords, accidentals, ledger lines, stems, flags, rests, and Guitar TAB.
"""

import math
import os
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor

from .note_utils import (
    clamp_midi,
    get_key_fifths,
    is_valid_number,
    midi_to_step_alter_octave,
    normalize_key_name,
)
from .instruments import get_instrument
from .musicxml_writer import decompose_divisions

# Diatonic step index from C0: C=0, D=1, E=2, F=3, G=4, A=5, B=6
_STEP_INDEX = {"C": 0, "D": 1, "E": 2, "F": 3, "G": 4, "A": 5, "B": 6}


def _diatonic_pos(step, octave):
    """Return integer diatonic step position (C4 = 28, E4 = 30, F4 = 31, etc.)."""
    return octave * 7 + _STEP_INDEX.get(step, 0)


def _bottom_line_diatonic(clef_sign, clef_line, octave_change=0):
    """
    Return the diatonic step corresponding to the bottom line (line 1) of a 5-line staff.
    - Treble (G on line 2 = G4=32): bottom line = E4 = 30
    - Bass (F on line 4 = F3=26): bottom line = G2 = 20
    - Alto (C on line 3 = C4=28): bottom line = F3 = 24
    """
    if clef_sign == "F":
        base = 20  # G2
    elif clef_sign == "C" and clef_line == 3:
        base = 24  # F3
    else:
        base = 30  # E4
    # If clef has octave_change = -1 (e.g. guitar 8vb), written pitch is 1 octave higher
    # relative to concert, OR if notes are concert, adjust visual staff reference:
    return base + (octave_change * 7 if octave_change else 0)


def _draw_clef_label(c, x, y_bottom, staff_h, clef_sign, octave_change=0):
    """Draw clean vector/typographic clef symbol on the staff."""
    c.saveState()
    c.setFillColor(HexColor("#0f172a"))
    if clef_sign == "G":
        c.setFont("Times-Bold", 24)
        c.drawString(x, y_bottom + 2, "G")
        c.setFont("Helvetica-Bold", 6.5)
        c.drawString(x + 3, y_bottom + staff_h + 3, "8vb" if octave_change == -1 else "Treble")
    elif clef_sign == "F":
        c.setFont("Times-Bold", 21)
        c.drawString(x, y_bottom + 6, "F")
        # Two dots around F4 line (line 4 from bottom = 3 * step)
        line_gap = staff_h / 4.0
        f_y = y_bottom + 3 * line_gap
        c.circle(x + 15, f_y + 2.5, 1.4, fill=1, stroke=0)
        c.circle(x + 15, f_y - 2.5, 1.4, fill=1, stroke=0)
        if octave_change == -1:
            c.setFont("Helvetica-Bold", 6.5)
            c.drawString(x + 2, y_bottom - 9, "8vb")
    elif clef_sign == "C":
        c.setFont("Times-Bold", 21)
        c.drawString(x, y_bottom + 5, "C")
        c.setFont("Helvetica-Bold", 6.5)
        c.drawString(x + 2, y_bottom + staff_h + 3, "Alto")
    elif clef_sign == "TAB":
        c.setFont("Helvetica-Bold", 8.5)
        tab_y = y_bottom + staff_h - 9
        for ch in ("T", "A", "B"):
            c.drawString(x + 3, tab_y, ch)
            tab_y -= 9.5
    c.restoreState()


def _draw_key_signature(c, x_start, y_bottom, line_gap, fifths, clef_sign):
    """Draw sharp/flat symbols for the key signature; returns x width consumed."""
    if fifths == 0:
        return 0.0
    c.saveState()
    c.setFillColor(HexColor("#0f172a"))
    c.setFont("Helvetica-Bold", 9)

    # Diatonic offsets from bottom line for F# C# G# D# A# E# B# (Treble vs Bass vs Alto)
    if clef_sign == "F":
        sharp_steps = [6, 3, 7, 4, 1, 5, 2]
        flat_steps = [2, 5, 1, 4, 0, 3, -1]
    elif clef_sign == "C":
        sharp_steps = [7, 4, 8, 5, 2, 6, 3]
        flat_steps = [3, 6, 2, 5, 1, 4, 0]
    else:
        sharp_steps = [8, 5, 9, 6, 3, 7, 4]
        flat_steps = [4, 7, 3, 6, 2, 5, 1]

    count = min(7, abs(fifths))
    symbol = "#" if fifths > 0 else "b"
    steps = sharp_steps if fifths > 0 else flat_steps

    for i in range(count):
        sy = y_bottom + steps[i] * (line_gap / 2.0) - 3
        c.drawString(x_start + i * 7, sy, symbol)

    c.restoreState()
    return count * 7 + 4


def _draw_time_signature(c, x, y_bottom, staff_h, num=4, den=4):
    c.saveState()
    c.setFillColor(HexColor("#0f172a"))
    c.setFont("Times-Bold", 14)
    c.drawCentredString(x + 6, y_bottom + staff_h * 0.52, str(num))
    c.drawCentredString(x + 6, y_bottom + 2, str(den))
    c.restoreState()
    return 18.0


def _draw_note_symbol(c, x, y_bottom, line_gap, bottom_diat, pitch, n_type, is_dot, key_name, is_chord_member=False):
    """Draw vector notehead, ledger lines, accidental, dot, stem, and flag."""
    step, alter, oct_val = midi_to_step_alter_octave(pitch, key_name=key_name)
    d_pos = _diatonic_pos(step, oct_val)
    step_offset = d_pos - bottom_diat
    ny = y_bottom + step_offset * (line_gap / 2.0)

    c.saveState()
    c.setStrokeColor(HexColor("#0f172a"))
    c.setFillColor(HexColor("#0f172a"))

    # Ledger lines below staff (step_offset <= -2) and above staff (step_offset >= 10)
    if step_offset <= -2:
        for s in range(-2, step_offset - 1, -2):
            ly = y_bottom + s * (line_gap / 2.0)
            c.setLineWidth(0.75)
            c.line(x - 6, ly, x + 6, ly)
    elif step_offset >= 10:
        for s in range(10, step_offset + 1, 2):
            ly = y_bottom + s * (line_gap / 2.0)
            c.setLineWidth(0.75)
            c.line(x - 6, ly, x + 6, ly)

    # Accidental
    if alter != 0:
        acc_char = "#" if alter > 0 else "b"
        c.setFont("Helvetica-Bold", 8.5)
        c.drawRightString(x - 5.5, ny - 2.8, acc_char)

    # Notehead (hollow for whole/half, solid for quarter/eighth/16th)
    filled = n_type not in ("whole", "half")
    c.saveState()
    c.translate(x, ny)
    c.rotate(-18)
    c.setLineWidth(1.0)
    c.ellipse(-3.5, -2.3, 3.5, 2.3, stroke=1, fill=1 if filled else 0)
    c.restoreState()

    # Augmentation dot
    if is_dot:
        dot_y = ny + (1.5 if step_offset % 2 == 0 else 0)
        c.circle(x + 6.5, dot_y, 1.2, fill=1, stroke=0)

    # Stem & Flags (skip whole notes and non-primary chord members' duplicate stems)
    if n_type != "whole" and not is_chord_member:
        stem_up = step_offset < 4
        stem_len = 20.0
        c.setLineWidth(0.95)
        if stem_up:
            sx = x + 3.2
            sy_end = ny + stem_len
            c.line(sx, ny, sx, sy_end)
            if n_type in ("eighth", "16th"):
                c.line(sx, sy_end, sx + 4.5, sy_end - 5.5)
            if n_type == "16th":
                c.line(sx, sy_end - 4, sx + 4.5, sy_end - 9.5)
        else:
            sx = x - 3.2
            sy_end = ny - stem_len
            c.line(sx, ny, sx, sy_end)
            if n_type in ("eighth", "16th"):
                c.line(sx, sy_end, sx + 4.5, sy_end + 5.5)
            if n_type == "16th":
                c.line(sx, sy_end + 4, sx + 4.5, sy_end + 9.5)

    c.restoreState()


def _draw_rest_symbol(c, x, y_bottom, staff_h, r_type):
    """Draw a clean vector rest indicator on the middle of the staff."""
    c.saveState()
    c.setFillColor(HexColor("#334155"))
    c.setStrokeColor(HexColor("#334155"))
    mid_y = y_bottom + staff_h * 0.5
    line_gap = staff_h / 4.0

    if r_type == "whole":
        c.rect(x - 4, y_bottom + 3 * line_gap - 3, 8, 3, fill=1, stroke=0)
    elif r_type == "half":
        c.rect(x - 4, y_bottom + 2 * line_gap, 8, 3, fill=1, stroke=0)
    elif r_type == "quarter":
        c.setLineWidth(1.3)
        c.line(x - 1.5, mid_y + 6, x + 2, mid_y + 2)
        c.line(x + 2, mid_y + 2, x - 2, mid_y - 2)
        c.line(x - 2, mid_y - 2, x + 1.5, mid_y - 6)
    elif r_type == "eighth":
        c.circle(x - 1.5, mid_y + 3, 1.5, fill=1, stroke=0)
        c.setLineWidth(1.1)
        c.line(x - 1, mid_y + 3, x + 2.5, mid_y + 4)
        c.line(x + 2.5, mid_y + 4, x - 1, mid_y - 5)
    else:
        c.circle(x - 1.5, mid_y + 4, 1.3, fill=1, stroke=0)
        c.circle(x - 2.0, mid_y, 1.3, fill=1, stroke=0)
        c.setLineWidth(1.0)
        c.line(x + 2.5, mid_y + 5, x - 1, mid_y - 6)

    c.restoreState()


def export_sheet_pdf(
    notes,
    output_path,
    title="MUSICA Transcribed Score",
    tempo_bpm=120.0,
    key_name="C Major",
    instrument_id="piano",
    difficulty="normal",
    pitch_mode="written",
    include_tab=False,
    time_signature=(4, 4),
    include_metadata=True,
):
    """
    Generate a multi-page vector PDF sheet music document locally using ReportLab.
    Returns output_path on success.
    """
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    inst = get_instrument(instrument_id)
    key_name = normalize_key_name(key_name)
    tempo_bpm = float(tempo_bpm) if is_valid_number(tempo_bpm) else 120.0
    tempo_bpm = max(20.0, min(300.0, tempo_bpm))

    num, den = time_signature
    divisions = 4
    quarter_seconds = 60.0 / tempo_bpm
    measure_duration_sec = (num * (4.0 / den)) * quarter_seconds
    measure_divisions = int(round(num * (4.0 / den) * divisions))
    fifths = get_key_fifths(key_name)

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

    max_time = max((n["start"] + n["duration"] for n in valid_notes), default=measure_duration_sec)
    total_measures = max(1, int(math.ceil(max_time / measure_duration_sec)))

    measure_notes = [[] for _ in range(total_measures)]
    for n in valid_notes:
        m_idx = max(0, min(total_measures - 1, int(n["start"] // measure_duration_sec)))
        measure_notes[m_idx].append(n)

    # Page layout geometry (US Letter: 612 x 792 pt)
    page_w, page_h = letter
    margin_x = 0.65 * inch
    usable_w = page_w - 2 * margin_x
    measures_per_system = 3 if total_measures >= 3 else max(1, total_measures)
    if inst["staves"] == 1 and not (inst["id"] == "guitar" and include_tab):
        measures_per_system = 4 if total_measures >= 4 else max(1, total_measures)

    is_grand = inst["staves"] == 2
    is_tab = inst["id"] == "guitar" and bool(include_tab)
    line_gap = 5.5
    staff_h = 4 * line_gap  # 22 pt for 5-line staff
    tab_line_gap = 6.0
    tab_h = 5 * tab_line_gap  # 30 pt for 6-line TAB

    if is_grand:
        system_height = 115.0
    elif is_tab:
        system_height = 122.0
    else:
        system_height = 78.0

    # Group measures into systems
    systems = [
        list(range(i, min(i + measures_per_system, total_measures)))
        for i in range(0, total_measures, measures_per_system)
    ]

    # Paginate systems
    pages = []
    first_page_top = page_h - 108.0
    other_page_top = page_h - 68.0
    bottom_limit = 56.0

    cur_page = []
    cur_y = first_page_top
    for sys_idx, m_indices in enumerate(systems):
        if cur_y - system_height < bottom_limit and cur_page:
            pages.append(cur_page)
            cur_page = []
            cur_y = other_page_top
        cur_page.append((m_indices, cur_y))
        cur_y -= system_height
    if cur_page:
        pages.append(cur_page)

    c = canvas.Canvas(output_path, pagesize=letter)
    c.setTitle(title or "MUSICA Sheet Music")
    c.setAuthor("MUSICA 2.0")

    total_pages = len(pages)

    for page_num, sys_list in enumerate(pages, start=1):
        # Page header
        if page_num == 1:
            c.setFillColor(HexColor("#0f172a"))
            c.setFont("Times-Bold", 18)
            c.drawCentredString(page_w / 2.0, page_h - 46, title or "Transcribed Music Score")

            if include_metadata:
                c.setFont("Helvetica", 9.5)
                c.setFillColor(HexColor("#475569"))
                pitch_lbl = f" ({pitch_mode.title()} Pitch)" if inst["supports_transposition_toggle"] else ""
                meta_line = (
                    f"Instrument: {inst['name']}{pitch_lbl}   |   "
                    f"Tempo: {tempo_bpm:.1f} BPM   |   "
                    f"Key: {key_name}   |   "
                    f"Time: {num}/{den}   |   "
                    f"Difficulty: {difficulty.title()}"
                )
                c.drawCentredString(page_w / 2.0, page_h - 64, meta_line)
                c.setStrokeColor(HexColor("#cbd5e1"))
                c.setLineWidth(0.75)
                c.line(margin_x, page_h - 74, page_w - margin_x, page_h - 74)
        else:
            c.setFont("Helvetica-Bold", 9)
            c.setFillColor(HexColor("#64748b"))
            c.drawString(margin_x, page_h - 36, title or "MUSICA Score")

        # Draw each system on this page
        for m_indices, top_y in sys_list:
            sys_x = margin_x
            # Compute y coordinates of staves inside system
            if is_grand:
                y_staff1 = top_y - staff_h - 14
                y_staff2 = y_staff1 - staff_h - 30
                sys_bottom = y_staff2
                sys_top = y_staff1 + staff_h
            elif is_tab:
                y_staff1 = top_y - staff_h - 14
                y_staff2 = y_staff1 - tab_h - 28
                sys_bottom = y_staff2
                sys_top = y_staff1 + staff_h
            else:
                y_staff1 = top_y - staff_h - 16
                y_staff2 = None
                sys_bottom = y_staff1
                sys_top = y_staff1 + staff_h

            # Draw staff lines across entire system
            c.setStrokeColor(HexColor("#334155"))
            c.setLineWidth(0.65)
            for i in range(5):
                ly = y_staff1 + i * line_gap
                c.line(sys_x, ly, sys_x + usable_w, ly)

            if is_grand:
                for i in range(5):
                    ly = y_staff2 + i * line_gap
                    c.line(sys_x, ly, sys_x + usable_w, ly)
            elif is_tab:
                for i in range(6):
                    ly = y_staff2 + i * tab_line_gap
                    c.line(sys_x, ly, sys_x + usable_w, ly)

            # Left system brace/barline
            c.setStrokeColor(HexColor("#0f172a"))
            c.setLineWidth(1.5 if (is_grand or is_tab) else 1.0)
            c.line(sys_x, sys_bottom, sys_x, sys_top)

            # Draw clefs, key signature, time signature (time sig on first measure of piece)
            is_first_system = (m_indices[0] == 0)
            header_x = sys_x + 6
            if is_grand:
                _draw_clef_label(c, header_x, y_staff1, staff_h, "G", 0)
                _draw_clef_label(c, header_x, y_staff2, staff_h, "F", 0)
                header_x += 22
                kw = _draw_key_signature(c, header_x, y_staff1, line_gap, fifths, "G")
                _draw_key_signature(c, header_x, y_staff2, line_gap, fifths, "F")
                header_x += kw
                if is_first_system:
                    tw = _draw_time_signature(c, header_x, y_staff1, staff_h, num, den)
                    _draw_time_signature(c, header_x, y_staff2, staff_h, num, den)
                    header_x += tw
            elif is_tab:
                _draw_clef_label(c, header_x, y_staff1, staff_h, "G", -1)
                _draw_clef_label(c, header_x, y_staff2, tab_h, "TAB", 0)
                header_x += 22
                kw = _draw_key_signature(c, header_x, y_staff1, line_gap, fifths, "G")
                header_x += kw
                if is_first_system:
                    tw = _draw_time_signature(c, header_x, y_staff1, staff_h, num, den)
                    header_x += tw
            else:
                clef_spec = inst["clefs"][0]
                _draw_clef_label(c, header_x, y_staff1, staff_h, clef_spec["sign"], clef_spec.get("octave_change", 0))
                header_x += 22
                kw = _draw_key_signature(c, header_x, y_staff1, line_gap, fifths, clef_spec["sign"])
                header_x += kw
                if is_first_system:
                    tw = _draw_time_signature(c, header_x, y_staff1, staff_h, num, den)
                    header_x += tw

            notes_area_x0 = header_x + 6
            notes_area_w = (sys_x + usable_w) - notes_area_x0
            meas_w = notes_area_w / max(1, len(m_indices))

            # Draw measures in this system
            for local_i, m_idx in enumerate(m_indices):
                mx0 = notes_area_x0 + local_i * meas_w
                mx1 = mx0 + meas_w
                m_start_sec = m_idx * measure_duration_sec

                # Measure number above staff
                c.setFont("Helvetica", 7)
                c.setFillColor(HexColor("#64748b"))
                c.drawString(mx0 + 2, sys_top + 4, str(m_idx + 1))

                # Measure barline at right edge (double bar at final measure)
                c.setStrokeColor(HexColor("#0f172a"))
                if m_idx == total_measures - 1:
                    c.setLineWidth(0.9)
                    c.line(mx1 - 3, sys_bottom, mx1 - 3, sys_top)
                    c.setLineWidth(2.0)
                    c.line(mx1, sys_bottom, mx1, sys_top)
                else:
                    c.setLineWidth(0.9)
                    c.line(mx1, sys_bottom, mx1, sys_top)

                m_list = measure_notes[m_idx]

                def _render_staff_notes(s_notes, y_ref, clef_s, clef_l, oct_ch=0, tab_mode=False):
                    if not s_notes:
                        _draw_rest_symbol(c, mx0 + meas_w * 0.5, y_ref, tab_h if tab_mode else staff_h, "whole")
                        return

                    # Quantize into onset buckets
                    buckets = {}
                    for sn in s_notes:
                        rel_s = max(0.0, sn["start"] - m_start_sec)
                        s_div = max(0, min(measure_divisions - 1, int(round((rel_s / quarter_seconds) * divisions))))
                        buckets.setdefault(s_div, []).append(sn)

                    sorted_onsets = sorted(buckets.keys())
                    cursor = 0
                    inner_pad = 10.0
                    inner_w = max(20.0, meas_w - 2 * inner_pad)

                    def _div_x(div_pos):
                        return mx0 + inner_pad + (div_pos / float(measure_divisions)) * inner_w

                    bottom_diat = _bottom_line_diatonic(clef_s, clef_l, oct_ch)

                    for o_idx, o_div in enumerate(sorted_onsets):
                        if o_div < cursor:
                            if cursor >= measure_divisions:
                                break
                            o_div = cursor

                        if o_div > cursor and not tab_mode:
                            rest_parts = decompose_divisions(o_div - cursor)
                            r_cursor = cursor
                            for r_d, r_t, _ in rest_parts:
                                _draw_rest_symbol(c, _div_x(r_cursor + r_d * 0.35), y_ref, staff_h, r_t)
                                r_cursor += r_d
                            cursor = o_div

                        chord = sorted(buckets[o_div], key=lambda item: item["pitch"])
                        next_o = sorted_onsets[o_idx + 1] if o_idx + 1 < len(sorted_onsets) else measure_divisions
                        max_av = max(1, min(measure_divisions - cursor, next_o - cursor))
                        raw_d = max(item["duration"] for item in chord)
                        act_d = max(1, min(max_av, int(round((raw_d / quarter_seconds) * divisions))))

                        parts = decompose_divisions(act_d)
                        nx = _div_x(o_div)
                        _, n_type, is_dot = parts[0]

                        if tab_mode:
                            for item in chord:
                                s_num = item.get("tab_string")
                                f_num = item.get("tab_fret")
                                if s_num and f_num is not None:
                                    # string 6 (low E) is bottom line (0), string 1 (high E) is top line (5)
                                    line_i = 6 - int(s_num)
                                    ty = y_ref + line_i * tab_line_gap - 2.5
                                    c.saveState()
                                    c.setFillColor(HexColor("#ffffff"))
                                    c.rect(nx - 4.5, ty - 1, 9, 8, fill=1, stroke=0)
                                    c.setFillColor(HexColor("#0f172a"))
                                    c.setFont("Helvetica-Bold", 7.5)
                                    c.drawCentredString(nx, ty, str(int(f_num)))
                                    c.restoreState()
                        else:
                            for c_idx, item in enumerate(chord):
                                _draw_note_symbol(
                                    c, nx, y_ref, line_gap, bottom_diat, item["pitch"],
                                    n_type, is_dot, key_name, is_chord_member=(c_idx > 0)
                                )
                        cursor += act_d

                    if cursor < measure_divisions and not tab_mode:
                        rest_parts = decompose_divisions(measure_divisions - cursor)
                        r_cursor = cursor
                        for r_d, r_t, _ in rest_parts:
                            _draw_rest_symbol(c, _div_x(r_cursor + r_d * 0.35), y_ref, staff_h, r_t)
                            r_cursor += r_d

                if is_grand:
                    s1 = [n for n in m_list if n["pitch"] >= 60]
                    s2 = [n for n in m_list if n["pitch"] < 60]
                    _render_staff_notes(s1, y_staff1, "G", 2, 0, False)
                    _render_staff_notes(s2, y_staff2, "F", 4, 0, False)
                elif is_tab:
                    _render_staff_notes(m_list, y_staff1, "G", 2, -1, False)
                    _render_staff_notes(m_list, y_staff2, "TAB", 5, 0, True)
                else:
                    cl = inst["clefs"][0]
                    _render_staff_notes(m_list, y_staff1, cl["sign"], cl["line"], cl.get("octave_change", 0), False)

        # Page footer
        c.setFont("Helvetica", 8)
        c.setFillColor(HexColor("#64748b"))
        c.drawString(margin_x, 28, "Generated locally by MUSICA 2.0 (100% Offline)")
        c.drawRightString(page_w - margin_x, 28, f"Page {page_num} of {total_pages}")
        c.showPage()

    c.save()
    return output_path
