import io
import math
import os
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
import xml.etree.ElementTree as ET
from xml.dom import minidom

import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.patches import Rectangle
from pypdf import PdfReader, PdfWriter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

try:
    import cadquery as cq

    HAS_CADQUERY = True
except ImportError:
    cq = None
    HAS_CADQUERY = False

XML_FILENAME = "pallet_configurations.xml"


def center_window(window: tk.Misc, width: int, height: int):
    """Center a Tkinter window on the screen."""
    window.update_idletasks()
    screen_w = window.winfo_screenwidth()
    screen_h = window.winfo_screenheight()
    x = max(0, (screen_w - width) // 2)
    y = max(0, (screen_h - height) // 2)
    window.geometry(f"{width}x{height}+{x}+{y}")


def _register_unicode_font():
    """Register a TrueType font supporting Unicode characters for ReportLab."""
    candidates = [
        ("DejaVu", "DejaVuSans.ttf"),
        ("DejaVu-Bold", "DejaVuSans-Bold.ttf"),
        ("Arial", "C:/Windows/Fonts/arial.ttf"),
        ("Arial-Bold", "C:/Windows/Fonts/arialbd.ttf"),
        ("DejaVu", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        ("DejaVu-Bold", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ]
    loaded = {}
    for name, path in candidates:
        if name not in loaded and os.path.exists(path):
            try:
                pdfmetrics.registerFont(TTFont(name, path))
                loaded[name] = True
            except Exception:
                pass
    if "DejaVu" in loaded and "DejaVu-Bold" in loaded:
        return "DejaVu", "DejaVu-Bold"
    if "Arial" in loaded and "Arial-Bold" in loaded:
        return "Arial", "Arial-Bold"
    return "Helvetica", "Helvetica-Bold"


FONT_REGULAR, FONT_BOLD = _register_unicode_font()


def calculate_pallet(
    width: float,
    length: float,
    board_thickness: float,
    board_width: float,
    beam_height: float,
    beam_width: float,
    target_gap: float,
    bottom_beam_count: int,
    longitudinal_beam_count: int,
    ippc: bool = False,
    bottom_cleat: bool = False,
    cleat_count: int = 3,
    cleat_height: float = 22.0,
    cleat_width: float = 95.0,
    side_beams: bool = False,
    side_beam_height: float = 95.0,
    side_beam_width: float = 95.0,
    offset_from_ends: bool = False,
):
    """Compute exact positions (in mm) for boards, side beams, cleats, and bottom/longitudinal beams."""
    if width <= 0 or length <= 0:
        raise ValueError("Pallet width and length must be positive.")
    if width > 2700 or length > 13600:
        raise ValueError("Dimensions exceed maximum truck size limits (13600 × 2700 mm).")
    if board_width <= 0 or board_thickness <= 0 or beam_width <= 0 or beam_height <= 0:
        raise ValueError("Board and beam dimensions must be positive.")
    if bottom_beam_count < 1 or longitudinal_beam_count < 1:
        raise ValueError("Counts of bottom and longitudinal beams must be at least 1.")
    if bottom_cleat and (cleat_count < 1 or cleat_height <= 0 or cleat_width <= 0):
        raise ValueError("Bottom cleat parameters must be positive.")
    if side_beams and (side_beam_height <= 0 or side_beam_width <= 0):
        raise ValueError("Side beam dimensions must be positive.")

    # 1. Calculate board count and evenly distributed gap along the pallet length
    gap_ref = max(0.0, target_gap)
    target_pitch = board_width + gap_ref
    total_board_slots = max(2, int(math.floor((length + gap_ref) / target_pitch)))

    while total_board_slots > 2 and (length - total_board_slots * board_width) / (total_board_slots - 1) < 0:
        total_board_slots -= 1

    if side_beams:
        # First and last slots are occupied by side beams -> two fewer inner boards
        board_count = max(0, total_board_slots - 2)
        y_first_side_beam = 0.0
        y_last_side_beam = max(0.0, length - side_beam_width)

        if board_count > 0:
            inner_start = side_beam_width
            inner_end = max(inner_start, length - side_beam_width)
            available_length = max(0.0, inner_end - inner_start)
            gap_count = board_count + 1
            actual_gap = max(0.0, (available_length - board_count * board_width) / gap_count)
            board_positions = [
                inner_start + actual_gap + i * (board_width + actual_gap)
                for i in range(board_count)
            ]
        else:
            actual_gap = max(0.0, length - 2 * side_beam_width)
            board_positions = []
    else:
        y_first_side_beam = None
        y_last_side_beam = None
        board_count = total_board_slots
        actual_gap = (length - board_count * board_width) / (board_count - 1)
        board_positions = [i * (board_width + actual_gap) for i in range(board_count)]

    # 2. Offset bottom cross-beams (and optional bottom cleats) inward from both ends along length
    if offset_from_ends:
        end_offset = side_beam_width if side_beams else board_width
        end_offset = min(end_offset, max(0.0, (length - beam_width) / 2.0))
    else:
        end_offset = 0.0

    y_start = end_offset
    y_end = max(y_start, length - end_offset - beam_width)

    if bottom_beam_count == 1:
        y_bottom_beams = [(y_start + y_end) / 2.0]
    else:
        bottom_pitch = (y_end - y_start) / (bottom_beam_count - 1)
        y_bottom_beams = [y_start + i * bottom_pitch for i in range(bottom_beam_count)]

    # 3. Longitudinal beams (run along pallet length, spaced across width)
    if longitudinal_beam_count == 1:
        x_longitudinal_beams = [max(0.0, (width - beam_width) / 2.0)]
    else:
        max_x = max(0.0, width - beam_width)
        longitudinal_pitch = max_x / (longitudinal_beam_count - 1)
        x_longitudinal_beams = [i * longitudinal_pitch for i in range(longitudinal_beam_count)]

    clear_longitudinal_gaps = [
        max(0.0, (x_longitudinal_beams[i + 1] - x_longitudinal_beams[i]) - beam_width)
        for i in range(len(x_longitudinal_beams) - 1)
    ]

    # 4. Bottom cleats on the underside beneath bottom beams (using the same end offset)
    if bottom_cleat:
        cleat_y0 = end_offset
        cleat_length = max(1.0, length - 2.0 * end_offset)
        if cleat_count == 1:
            x_cleats = [max(0.0, (width - cleat_width) / 2.0)]
        else:
            max_xc = max(0.0, width - cleat_width)
            cleat_pitch = max_xc / (cleat_count - 1)
            x_cleats = [i * cleat_pitch for i in range(cleat_count)]
    else:
        cleat_y0 = 0.0
        cleat_length = length
        x_cleats = []

    return {
        "width": width,
        "length": length,
        "board_thickness": board_thickness,
        "board_width": board_width,
        "beam_height": beam_height,
        "beam_width": beam_width,
        "target_gap": target_gap,
        "actual_gap": actual_gap,
        "board_count": board_count,
        "board_positions": board_positions,
        "y_bottom_beams": y_bottom_beams,
        "end_offset": end_offset,
        "longitudinal_beam_count": longitudinal_beam_count,
        "x_longitudinal_beams": x_longitudinal_beams,
        "clear_longitudinal_gaps": clear_longitudinal_gaps,
        "ippc": ippc,
        "bottom_cleat": bottom_cleat,
        "cleat_count": len(x_cleats),
        "x_cleats": x_cleats,
        "cleat_y0": cleat_y0,
        "cleat_length": cleat_length,
        "cleat_height": cleat_height,
        "cleat_width": cleat_width,
        "side_beams": side_beams,
        "side_beam_height": side_beam_height,
        "side_beam_width": side_beam_width,
        "y_first_side_beam": y_first_side_beam,
        "y_last_side_beam": y_last_side_beam,
        "offset_from_ends": offset_from_ends,
    }


def _build_pdf_title(data: dict) -> str:
    base = f"Pallet {data['width']:.0f} × {data['length']:.0f} mm"
    if data.get("ippc"):
        return f"{base} - Heat treated per IPPC for overseas export"
    return base


def _iso_pt(x, y, z):
    ang_x = math.radians(-16.0)
    ang_y = math.radians(24.0)
    u = x * math.cos(ang_x) + y * math.cos(ang_y)
    v = x * math.sin(ang_x) + y * math.sin(ang_y) + z
    return u, v


def _get_3d_parts_with_names(data: dict):
    """Return named 3D boxes (name, x0, y0, z0, dx, dy, dz, col_top, col_front_x, col_right_y, lw) in draw order."""
    W = data["width"]
    L = data["length"]
    tp = data["board_thickness"]
    wp = data["board_width"]
    hh = data["beam_height"]
    wh = data["beam_width"]

    z_cleat = 0.0
    z_bottom = data["cleat_height"] if data["bottom_cleat"] else 0.0
    z_long = z_bottom + hh
    z_boards = z_long + hh

    parts = []

    if data["bottom_cleat"]:
        for idx, xc in enumerate(sorted(data["x_cleats"]), start=1):
            parts.append(
                (
                    f"Bottom_cleat_{idx:02d}",
                    xc,
                    data["cleat_y0"],
                    z_cleat,
                    data["cleat_width"],
                    data["cleat_length"],
                    data["cleat_height"],
                    "#B89E48",
                    "#A38936",
                    "#8E7528",
                    0.42,
                )
            )

    for idx, yb in enumerate(sorted(data["y_bottom_beams"], reverse=True), start=1):
        parts.append(
            (
                f"Bottom_beam_{idx:02d}",
                0.0,
                yb,
                z_bottom,
                W,
                wh,
                hh,
                "#D6BE68",
                "#C4AA52",
                "#AD933E",
                0.45,
            )
        )

    for idx, xl in enumerate(sorted(data["x_longitudinal_beams"]), start=1):
        parts.append(
            (
                f"Longitudinal_beam_{idx:02d}",
                xl,
                0.0,
                z_long,
                wh,
                L,
                hh,
                "#EFE09A",
                "#DFC872",
                "#C7AF58",
                0.45,
            )
        )

    top_items = []
    if data["side_beams"]:
        top_items.append(
            (
                "Side_beam_01",
                data["y_first_side_beam"],
                data["side_beam_width"],
                data["side_beam_height"],
                z_long + hh,
                "#E8CE72",
                "#D2B658",
                "#B99D42",
                0.5,
            )
        )
        top_items.append(
            (
                "Side_beam_02",
                data["y_last_side_beam"],
                data["side_beam_width"],
                data["side_beam_height"],
                z_long + hh,
                "#E8CE72",
                "#D2B658",
                "#B99D42",
                0.5,
            )
        )
    for idx, y_board in enumerate(data["board_positions"], start=1):
        top_items.append(
            (
                f"Board_{idx:02d}",
                y_board,
                wp,
                tp,
                z_boards,
                "#FFF2B8",
                "#EEDB8E",
                "#D4BF6E",
                0.4,
            )
        )

    for name, y_pos, dy_val, dz_val, z_base, c_top, c_fx, c_ry, lw_val in sorted(
        top_items, key=lambda item: item[1], reverse=True
    ):
        parts.append((name, 0.0, y_pos, z_base, W, dy_val, dz_val, c_top, c_fx, c_ry, lw_val))

    return parts


def _get_3d_boxes(data: dict):
    """Return 3D boxes (x0, y0, z0, dx, dy, dz, col_top, col_front_x, col_right_y, lw) in draw order."""
    return [item[1:] for item in _get_3d_parts_with_names(data)]


def export_to_stp(data: dict, output_stp: str):
    """Export a 3D STEP (.stp) assembly with individual parts using CadQuery."""
    if not HAS_CADQUERY or cq is None:
        raise RuntimeError(
            "The 'cadquery' package is not installed. Install it with: pip install cadquery"
        )

    assembly = cq.Assembly(name=f"Pallet_{int(data['width'])}x{int(data['length'])}")
    part_count = 0

    for name, x0, y0, z0, dx, dy, dz, *_ in _get_3d_parts_with_names(data):
        if dx <= 0 or dy <= 0 or dz <= 0:
            continue
        part = (
            cq.Workplane("XY")
            .box(float(dx), float(dy), float(dz), centered=False)
            .translate((float(x0), float(y0), float(z0)))
        )
        assembly.add(part, name=name)
        part_count += 1

    if part_count == 0:
        raise ValueError("Pallet model contains no parts to export.")

    assembly.save(output_stp, "STEP")


def _draw_polygon_rl(c: canvas.Canvas, pts, fill_hex, stroke_hex="#3D3412", lw=0.45):
    p = c.beginPath()
    p.moveTo(pts[0][0], pts[0][1])
    for px, py in pts[1:]:
        p.lineTo(px, py)
    p.close()
    c.setFillColor(colors.HexColor(fill_hex))
    c.setStrokeColor(colors.HexColor(stroke_hex))
    c.setLineWidth(lw)
    c.drawPath(p, fill=1, stroke=1)


def _draw_box_rl(c: canvas.Canvas, x0, y0, z0, dx, dy, dz, col_top, col_front_x, col_right_y, tr, lw=0.45):
    p000 = tr(*_iso_pt(x0, y0, z0))
    p100 = tr(*_iso_pt(x0 + dx, y0, z0))
    p110 = tr(*_iso_pt(x0 + dx, y0 + dy, z0))
    p001 = tr(*_iso_pt(x0, y0, z0 + dz))
    p101 = tr(*_iso_pt(x0 + dx, y0, z0 + dz))
    p111 = tr(*_iso_pt(x0 + dx, y0 + dy, z0 + dz))
    p011 = tr(*_iso_pt(x0, y0 + dy, z0 + dz))

    _draw_polygon_rl(c, [p000, p100, p101, p001], col_front_x, lw=lw)
    _draw_polygon_rl(c, [p100, p110, p111, p101], col_right_y, lw=lw)
    _draw_polygon_rl(c, [p001, p101, p111, p011], col_top, lw=lw)


def _draw_arrow_rl(c: canvas.Canvas, x1, y1, x2, y2, bidirectional=True, size=4.5):
    c.setStrokeColor(colors.HexColor("#111111"))
    c.setFillColor(colors.HexColor("#111111"))
    c.setLineWidth(0.75)
    c.line(x1, y1, x2, y2)

    ang = math.atan2(y2 - y1, x2 - x1)
    for px, py, s in [(x2, y2, 1.0)] + ([(x1, y1, -1.0)] if bidirectional else []):
        a1 = ang + math.pi - 0.38 if s > 0 else ang - 0.38
        a2 = ang + math.pi + 0.38 if s > 0 else ang + 0.38
        p = c.beginPath()
        p.moveTo(px, py)
        p.lineTo(px + size * math.cos(a1), py + size * math.sin(a1))
        p.lineTo(px + size * math.cos(a2), py + size * math.sin(a2))
        p.close()
        c.drawPath(p, fill=1, stroke=0)


def generate_page1_reportlab(data: dict) -> bytes:
    """Generate page 1 of the PDF using ReportLab: vector 3D view with dimensions."""
    buf = io.BytesIO()
    page_w, page_h = landscape(A4)
    c = canvas.Canvas(buf, pagesize=(page_w, page_h))

    W = data["width"]
    L = data["length"]
    tp = data["board_thickness"]
    wp = data["board_width"]
    hh = data["beam_height"]
    g = data["actual_gap"]

    z_bottom = data["cleat_height"] if data["bottom_cleat"] else 0.0
    z_long = z_bottom + hh
    z_boards = z_long + hh

    max_top_z = z_boards + tp
    if data["side_beams"]:
        max_top_z = max(max_top_z, z_long + hh + data["side_beam_height"])

    c.setFont(FONT_BOLD, 12 if data["ippc"] else 15)
    c.setFillColor(colors.HexColor("#111111"))
    c.drawCentredString(page_w / 2.0, page_h - 36, _build_pdf_title(data))

    corners_3d = [
        (0, 0, 0),
        (W, 0, 0),
        (W, L, 0),
        (0, L, 0),
        (0, 0, max_top_z),
        (W, 0, max_top_z),
        (W, L, max_top_z),
        (0, L, max_top_z),
    ]
    iso_pts = [_iso_pt(x, y, z) for x, y, z in corners_3d]
    min_u = min(p[0] for p in iso_pts)
    max_u = max(p[0] for p in iso_pts)
    min_v = min(p[1] for p in iso_pts)
    max_v = max(p[1] for p in iso_pts)

    draw_w = page_w - 140
    draw_h = page_h - 140
    scale = min(draw_w / max(1.0, max_u - min_u), draw_h / max(1.0, max_v - min_v))

    center_u = (min_u + max_u) / 2.0
    center_v = (min_v + max_v) / 2.0
    target_x = page_w / 2.0 - 10
    target_y = page_h / 2.0 + 4

    def tr(u, v):
        return target_x + (u - center_u) * scale, target_y + (v - center_v) * scale

    for x0, y0, z0, dx, dy, dz, c_top, c_fx, c_ry, lw_val in _get_3d_boxes(data):
        _draw_box_rl(c, x0, y0, z0, dx, dy, dz, c_top, c_fx, c_ry, tr=tr, lw=lw_val)

    # Width dimension
    s_p1 = tr(*_iso_pt(0.0, 0.0, 0.0))
    s_p2 = tr(*_iso_pt(W, 0.0, 0.0))
    off_s_x, off_s_y = -10.0, -34.0
    c.setStrokeColor(colors.HexColor("#222222"))
    c.setLineWidth(0.55)
    c.line(s_p1[0], s_p1[1], s_p1[0] + off_s_x, s_p1[1] + off_s_y - 5)
    c.line(s_p2[0], s_p2[1], s_p2[0] + off_s_x, s_p2[1] + off_s_y - 5)
    _draw_arrow_rl(c, s_p1[0] + off_s_x, s_p1[1] + off_s_y, s_p2[0] + off_s_x, s_p2[1] + off_s_y)

    c.saveState()
    c.translate((s_p1[0] + s_p2[0]) / 2.0 + off_s_x, (s_p1[1] + s_p2[1]) / 2.0 + off_s_y + 5)
    c.rotate(-16.0)
    c.setFont(FONT_BOLD, 9)
    c.drawCentredString(0, 0, f"Width = {W:.0f} mm")
    c.restoreState()

    # Length dimension
    d_p1 = tr(*_iso_pt(W, 0.0, 0.0))
    d_p2 = tr(*_iso_pt(W, L, 0.0))
    off_d_x, off_d_y = 26.0, -28.0
    c.setLineWidth(0.55)
    c.line(d_p1[0], d_p1[1], d_p1[0] + off_d_x + 4, d_p1[1] + off_d_y - 4)
    c.line(d_p2[0], d_p2[1], d_p2[0] + off_d_x + 4, d_p2[1] + off_d_y - 4)
    _draw_arrow_rl(c, d_p1[0] + off_d_x, d_p1[1] + off_d_y, d_p2[0] + off_d_x, d_p2[1] + off_d_y)

    c.saveState()
    c.translate((d_p1[0] + d_p2[0]) / 2.0 + off_d_x - 3, (d_p1[1] + d_p2[1]) / 2.0 + off_d_y + 6)
    c.rotate(24.0)
    c.setFont(FONT_BOLD, 9)
    c.drawCentredString(0, 0, f"Length = {L:.0f} mm")
    c.restoreState()

    # Board gap callout
    if len(data["board_positions"]) >= 2:
        m1 = tr(*_iso_pt(W, data["board_positions"][0] + wp, z_boards + tp))
        m2 = tr(*_iso_pt(W, data["board_positions"][1], z_boards + tp))
        ox, oy = 18.0, -14.0
        c.setLineWidth(0.5)
        c.line(m1[0], m1[1], m1[0] + ox + 4, m1[1] + oy - 3)
        c.line(m2[0], m2[1], m2[0] + ox + 4, m2[1] + oy - 3)
        c.setFont(FONT_BOLD, 8)
        c.drawString(m2[0] + ox + 7, m2[1] + oy - 4, f"~{g:.1f} mm")

    c.showPage()
    c.save()
    return buf.getvalue()


def add_dimension_2d(ax, p1, p2, text, offset=80.0, horizontal=True, fontsize=8.5, text_above=True):
    """Draw a 2D engineering dimension line between points p1 and p2."""
    x1, y1 = p1
    x2, y2 = p2
    if horizontal:
        yk = y1 + offset
        ax.plot([x1, x1], [y1, yk], color="#222222", lw=0.65, ls="--")
        ax.plot([x2, x2], [y2, yk], color="#222222", lw=0.65, ls="--")
        ax.annotate(
            "",
            xy=(x2, yk),
            xytext=(x1, yk),
            arrowprops=dict(arrowstyle="<->", color="#111111", lw=1.0, shrinkA=0, shrinkB=0),
        )
        if text_above:
            ty = yk + 18.0
            va = "bottom"
        else:
            ty = yk - 22.0
            va = "top"
        ax.text(
            (x1 + x2) / 2.0,
            ty,
            text,
            ha="center",
            va=va,
            fontsize=fontsize,
            fontweight="bold",
            color="#111111",
            bbox=dict(boxstyle="round,pad=0.18", fc="white", ec="none", alpha=0.92),
        )
    else:
        xk = x1 + offset
        ax.plot([x1, xk], [y1, y1], color="#222222", lw=0.65, ls="--")
        ax.plot([x2, xk], [y2, y2], color="#222222", lw=0.65, ls="--")
        ax.annotate(
            "",
            xy=(xk, y2),
            xytext=(xk, y1),
            arrowprops=dict(arrowstyle="<->", color="#111111", lw=1.0, shrinkA=0, shrinkB=0),
        )
        tx = xk + (26.0 if offset >= 0 else -26.0)
        ax.text(
            tx,
            (y1 + y2) / 2.0,
            text,
            ha="left" if tx >= xk else "right",
            va="center",
            rotation=90,
            fontsize=fontsize,
            fontweight="bold",
            color="#111111",
            bbox=dict(boxstyle="round,pad=0.18", fc="white", ec="none", alpha=0.92),
        )


def add_small_horizontal_dimension(ax, x_left, x_right, y_ref, offset, text, fontsize=7.5):
    """Dimension helper for narrow gaps using external leader arrows."""
    yk = y_ref + offset
    ax.plot([x_left, x_left], [y_ref, yk], color="#222222", lw=0.65, ls="--")
    ax.plot([x_right, x_right], [y_ref, yk], color="#222222", lw=0.65, ls="--")
    ax.plot([x_left, x_right], [yk, yk], color="#111111", lw=0.9)

    span = max(35.0, (x_right - x_left) * 1.1)
    ax.annotate(
        "",
        xy=(x_left, yk),
        xytext=(x_left - span, yk),
        arrowprops=dict(arrowstyle="->", color="#111111", lw=0.9, shrinkA=0, shrinkB=0),
    )
    ax.annotate(
        "",
        xy=(x_right, yk),
        xytext=(x_right + span, yk),
        arrowprops=dict(arrowstyle="->", color="#111111", lw=0.9, shrinkA=0, shrinkB=0),
    )

    ax.text(
        (x_left + x_right) / 2.0,
        yk + (22.0 if offset >= 0 else -26.0),
        text,
        ha="center",
        va="bottom" if offset >= 0 else "top",
        fontsize=fontsize,
        fontweight="bold",
        color="#111111",
        bbox=dict(boxstyle="round,pad=0.18", fc="white", ec="none", alpha=0.92),
    )


def add_callout(ax, target_pt, text_pt, text, fontsize=7.8, color="#1E3A8A"):
    """Draw a leader arrow from a pallet part to a dimension label."""
    ax.annotate(
        text,
        xy=target_pt,
        xytext=text_pt,
        fontsize=fontsize,
        fontweight="bold",
        color=color,
        ha="center",
        va="center",
        bbox=dict(boxstyle="round,pad=0.22", fc="#FFFDF5", ec=color, lw=0.75),
        arrowprops=dict(arrowstyle="->", color=color, lw=0.9, shrinkA=0, shrinkB=1),
    )


def generate_pages23_matplotlib(data: dict) -> bytes:
    """Generate pages 2 and 3 (top view, side view, front view, and summary table)."""
    buf = io.BytesIO()
    W = data["width"]
    L = data["length"]
    tp = data["board_thickness"]
    wp = data["board_width"]
    hh = data["beam_height"]
    wh = data["beam_width"]
    g = data["actual_gap"]
    pallet_title = _build_pdf_title(data)
    title_fontsize = 11.5 if data["ippc"] else 14

    z_cleat = 0.0
    z_bottom = data["cleat_height"] if data["bottom_cleat"] else 0.0
    z_long = z_bottom + hh
    z_boards = z_long + hh

    total_height = z_boards + tp
    if data["side_beams"]:
        total_height = max(total_height, z_long + hh + data["side_beam_height"])

    gaps_str = (
        ", ".join(f"~{m:.0f} mm" for m in data["clear_longitudinal_gaps"])
        if data["clear_longitudinal_gaps"]
        else "—"
    )

    with PdfPages(buf) as pdf:
        # Page 2: Top view + Side view
        fig2, (ax_top, ax_side) = plt.subplots(
            2, 1, figsize=(11.69, 8.27), gridspec_kw={"height_ratios": [1.05, 1.1]}
        )
        fig2.suptitle(pallet_title, fontsize=title_fontsize, fontweight="bold")

        for xl in data["x_longitudinal_beams"]:
            ax_top.add_patch(
                Rectangle(
                    (0, xl),
                    L,
                    wh,
                    facecolor="#D6C278",
                    edgecolor="#7A6A2E",
                    linestyle="--",
                    linewidth=0.8,
                    alpha=0.55,
                )
            )

        if data["side_beams"]:
            ax_top.add_patch(
                Rectangle(
                    (data["y_first_side_beam"], 0),
                    data["side_beam_width"],
                    W,
                    facecolor="#E8CE72",
                    edgecolor="#3B3212",
                    linewidth=0.9,
                )
            )
            ax_top.add_patch(
                Rectangle(
                    (data["y_last_side_beam"], 0),
                    data["side_beam_width"],
                    W,
                    facecolor="#E8CE72",
                    edgecolor="#3B3212",
                    linewidth=0.9,
                )
            )

        for x_board in data["board_positions"]:
            ax_top.add_patch(
                Rectangle(
                    (x_board, 0),
                    wp,
                    W,
                    facecolor="#F5E6A3",
                    edgecolor="#4A3F16",
                    linewidth=0.65,
                )
            )

        add_dimension_2d(ax_top, (0, W), (L, W), f"Length = {L:.0f} mm", offset=max(85.0, W * 0.12), horizontal=True)
        add_dimension_2d(ax_top, (L, 0), (L, W), f"Width = {W:.0f} mm", offset=max(110.0, L * 0.025), horizontal=False)

        if len(data["board_positions"]) >= 2:
            m_left = data["board_positions"][0] + wp
            m_right = data["board_positions"][1]
            if (m_right - m_left) < max(90.0, L * 0.015):
                add_small_horizontal_dimension(
                    ax_top,
                    m_left,
                    m_right,
                    y_ref=W * 0.5,
                    offset=W * 0.22,
                    text=f"gap ~{g:.1f} mm",
                    fontsize=7.5,
                )
            else:
                add_dimension_2d(
                    ax_top,
                    (m_left, W * 0.5),
                    (m_right, W * 0.5),
                    f"gap ~{g:.1f} mm",
                    offset=W * 0.22,
                    horizontal=True,
                    fontsize=7.5,
                )

        if data["board_positions"]:
            p0_x = data["board_positions"][0]
            p1_x = p0_x + wp
            off_board = -max(95.0, W * 0.14)
            add_small_horizontal_dimension(
                ax_top,
                p0_x,
                p1_x,
                y_ref=0.0,
                offset=off_board,
                text=f"board {wp:.0f} mm",
                fontsize=7.5,
            )

        ax_top.set_xlim(-max(160.0, L * 0.035), L + max(260.0, L * 0.06))
        ax_top.set_ylim(-max(235.0, W * 0.36), W + max(220.0, W * 0.30))
        ax_top.set_aspect("equal", adjustable="box")
        ax_top.axis("off")

        # Side view
        if data["bottom_cleat"]:
            ax_side.add_patch(
                Rectangle(
                    (data["cleat_y0"], z_cleat),
                    data["cleat_length"],
                    data["cleat_height"],
                    facecolor="#B89E48",
                    edgecolor="#3B3212",
                    linewidth=0.8,
                )
            )

        for yb in data["y_bottom_beams"]:
            ax_side.add_patch(
                Rectangle(
                    (yb, z_bottom),
                    wh,
                    hh,
                    facecolor="#C9B058",
                    edgecolor="#3B3212",
                    linewidth=0.9,
                )
            )

        ax_side.add_patch(
            Rectangle(
                (0, z_long),
                L,
                hh,
                facecolor="#E5D17E",
                edgecolor="#4A3F16",
                linewidth=0.8,
            )
        )

        if data["side_beams"]:
            ax_side.add_patch(
                Rectangle(
                    (data["y_first_side_beam"], z_long + hh),
                    data["side_beam_width"],
                    data["side_beam_height"],
                    facecolor="#E8CE72",
                    edgecolor="#3B3212",
                    linewidth=0.9,
                )
            )
            ax_side.add_patch(
                Rectangle(
                    (data["y_last_side_beam"], z_long + hh),
                    data["side_beam_width"],
                    data["side_beam_height"],
                    facecolor="#E8CE72",
                    edgecolor="#3B3212",
                    linewidth=0.9,
                )
            )

        for x_board in data["board_positions"]:
            ax_side.add_patch(
                Rectangle(
                    (x_board, z_boards),
                    wp,
                    tp,
                    facecolor="#F7E9AC",
                    edgecolor="#4A3F16",
                    linewidth=0.65,
                )
            )

        if len(data["y_bottom_beams"]) >= 2:
            dim_y_ref = total_height + max(55.0, total_height * 0.30)
            for i in range(len(data["y_bottom_beams"]) - 1):
                y_left = data["y_bottom_beams"][i] + wh
                y_right = data["y_bottom_beams"][i + 1]
                bottom_span = max(0.0, y_right - y_left)
                add_dimension_2d(
                    ax_side,
                    (y_left, dim_y_ref),
                    (y_right, dim_y_ref),
                    f"{bottom_span:.0f} mm",
                    offset=max(45.0, total_height * 0.25),
                    horizontal=True,
                    fontsize=7.5,
                    text_above=True,
                )
                ax_side.plot(
                    [y_left, y_left],
                    [z_bottom + hh, dim_y_ref + max(45.0, total_height * 0.25)],
                    color="#222222",
                    lw=0.6,
                    ls="--",
                )
                ax_side.plot(
                    [y_right, y_right],
                    [z_bottom + hh, dim_y_ref + max(45.0, total_height * 0.25)],
                    color="#222222",
                    lw=0.6,
                    ls="--",
                )

        add_dimension_2d(
            ax_side,
            (L, 0),
            (L, total_height),
            f"Total height {total_height:.0f} mm",
            offset=max(110.0, L * 0.025),
            horizontal=False,
            fontsize=8.0,
        )
        add_dimension_2d(
            ax_side,
            (0, 0),
            (L, 0),
            f"Length = {L:.0f} mm",
            offset=-max(145.0, total_height * 0.75),
            horizontal=True,
            text_above=False,
        )

        first_yb = data["y_bottom_beams"][0]
        add_callout(
            ax_side,
            (first_yb + wh / 2.0, z_bottom + hh / 2.0),
            (max(420.0, L * 0.08), -max(70.0, total_height * 0.36)),
            f"Bottom beam {hh:.0f}×{wh:.0f} mm",
            fontsize=7.5,
        )

        add_callout(
            ax_side,
            (L * 0.5, z_long + hh * 0.5),
            (L * 0.5, z_long + hh * 0.5),
            f"Longitudinal beam {hh:.0f}×{wh:.0f} mm",
            fontsize=7.5,
        )

        if data["board_positions"]:
            first_board_x = data["board_positions"][0]
            add_callout(
                ax_side,
                (first_board_x + wp / 2.0, z_boards + tp / 2.0),
                (max(520.0, L * 0.10), total_height + max(25.0, total_height * 0.14)),
                f"Board {tp:.0f}×{wp:.0f} mm",
                fontsize=7.5,
            )

        if data["side_beams"]:
            add_callout(
                ax_side,
                (
                    data["y_first_side_beam"] + data["side_beam_width"] / 2.0,
                    z_long + hh + data["side_beam_height"] / 2.0,
                ),
                (max(1650.0, L * 0.28), total_height + max(25.0, total_height * 0.14)),
                f"Side beam {data['side_beam_height']:.0f}×{data['side_beam_width']:.0f} mm",
                fontsize=7.5,
            )

        if data["bottom_cleat"]:
            target_x_cleat = first_yb + wh + max(140.0, L * 0.025)
            add_callout(
                ax_side,
                (target_x_cleat, z_cleat + data["cleat_height"] * 0.5),
                (max(1650.0, L * 0.28), -max(70.0, total_height * 0.36)),
                f"Bottom cleat {data['cleat_height']:.0f}×{data['cleat_width']:.0f} mm",
                fontsize=7.5,
            )

        ax_side.set_xlim(-max(140.0, L * 0.03), L + max(260.0, L * 0.06))
        ax_side.set_ylim(-max(225.0, total_height * 1.15), total_height + max(195.0, total_height * 1.05))
        ax_side.set_aspect("equal", adjustable="box")
        ax_side.axis("off")

        fig2.tight_layout(rect=[0, 0, 1, 0.95])
        pdf.savefig(fig2)
        plt.close(fig2)

        # Page 3: Front view + Summary table
        fig3, (ax_front, ax_tbl) = plt.subplots(
            2, 1, figsize=(11.69, 8.27), gridspec_kw={"height_ratios": [1.1, 1.0]}
        )
        fig3.suptitle(pallet_title, fontsize=title_fontsize, fontweight="bold")

        if data["bottom_cleat"]:
            for xc in data["x_cleats"]:
                ax_front.add_patch(
                    Rectangle(
                        (xc, z_cleat),
                        data["cleat_width"],
                        data["cleat_height"],
                        facecolor="#B89E48",
                        edgecolor="#3B3212",
                        linewidth=0.85,
                    )
                )

        ax_front.add_patch(
            Rectangle((0, z_bottom), W, hh, facecolor="#C9B058", edgecolor="#3B3212", linewidth=0.9)
        )
        for xl in data["x_longitudinal_beams"]:
            ax_front.add_patch(
                Rectangle((xl, z_long), wh, hh, facecolor="#E5D17E", edgecolor="#4A3F16", linewidth=0.9)
            )

        if data["side_beams"]:
            ax_front.add_patch(
                Rectangle(
                    (0, z_long + hh),
                    W,
                    data["side_beam_height"],
                    facecolor="#E8CE72",
                    edgecolor="#3B3212",
                    linewidth=0.9,
                )
            )
        else:
            ax_front.add_patch(
                Rectangle((0, z_boards), W, tp, facecolor="#F7E9AC", edgecolor="#4A3F16", linewidth=0.8)
            )

        add_dimension_2d(
            ax_front,
            (0, total_height),
            (W, total_height),
            f"Width = {W:.0f} mm",
            offset=max(45.0, total_height * 0.25),
            horizontal=True,
            text_above=True,
        )

        for i, m in enumerate(data["clear_longitudinal_gaps"]):
            x_start = data["x_longitudinal_beams"][i] + wh
            x_end = data["x_longitudinal_beams"][i + 1]
            add_dimension_2d(
                ax_front,
                (x_start, z_long + hh * 0.5),
                (x_end, z_long + hh * 0.5),
                f"gap ~{m:.0f} mm",
                offset=-max(35.0, hh * 0.35),
                horizontal=True,
                fontsize=7.5,
                text_above=True,
            )

        add_callout(
            ax_front,
            (0.0, z_bottom + hh * 0.5),
            (-max(220.0, W * 0.26), z_bottom + hh * 0.5),
            f"Bottom beam\n{hh:.0f}×{wh:.0f} mm",
            fontsize=7.5,
        )
        add_callout(
            ax_front,
            (data["x_longitudinal_beams"][0] + wh / 2.0, z_long + hh / 2.0),
            (-max(220.0, W * 0.26), z_long + hh + max(35.0, hh * 0.38)),
            f"Longitudinal beam\n{hh:.0f}×{wh:.0f} mm",
            fontsize=7.5,
        )
        if data["side_beams"]:
            add_callout(
                ax_front,
                (W * 0.85, z_long + hh + data["side_beam_height"] / 2.0),
                (W + max(230.0, W * 0.28), z_long + hh + data["side_beam_height"] / 2.0),
                f"Side beam\n{data['side_beam_height']:.0f}×{data['side_beam_width']:.0f} mm",
                fontsize=7.5,
            )
        else:
            add_callout(
                ax_front,
                (W * 0.85, z_boards + tp / 2.0),
                (W + max(230.0, W * 0.28), z_boards + tp / 2.0),
                f"Board\n{tp:.0f}×{wp:.0f} mm",
                fontsize=7.5,
            )

        if data["bottom_cleat"]:
            last_cleat_x = data["x_cleats"][-1] + data["cleat_width"] / 2.0
            add_callout(
                ax_front,
                (last_cleat_x, z_cleat + data["cleat_height"] * 0.5),
                (W + max(230.0, W * 0.28), z_cleat + data["cleat_height"] * 0.5),
                f"Bottom cleat\n{data['cleat_height']:.0f}×{data['cleat_width']:.0f} mm",
                fontsize=7.5,
            )

        ax_front.set_xlim(-max(340.0, W * 0.40), W + max(360.0, W * 0.44))
        ax_front.set_ylim(-max(130.0, total_height * 0.85), total_height + max(105.0, total_height * 0.58))
        ax_front.set_aspect("equal", adjustable="box")
        ax_front.axis("off")

        ax_tbl.axis("off")
        table_rows = [
            ["Pallet size (W × L)", f"{W:.0f} × {L:.0f} mm"],
            ["Top boards (thick. × width)", f"{tp:.0f} × {wp:.0f} mm"],
            ["Beams (height × width)", f"{hh:.0f} × {wh:.0f} mm"],
            ["Target / actual board gap", f"~{data['target_gap']:.1f} mm  /  ~{g:.2f} mm"],
            ["Top board count", f"{data['board_count']} pcs"],
            ["Bottom beam count", f"{len(data['y_bottom_beams'])} pcs (end offset: {data['end_offset']:.0f} mm)"],
            ["Longitudinal beam count", f"{data['longitudinal_beam_count']} pcs (gaps: {gaps_str})"],
            [
                "Bottom cleat",
                f"Yes — {data['cleat_count']} pcs ({data['cleat_height']:.0f}×{data['cleat_width']:.0f} mm, end offset: {data['end_offset']:.0f} mm)"
                if data["bottom_cleat"]
                else "No",
            ],
            [
                "Side beams (2 pcs on top)",
                f"Yes ({data['side_beam_height']:.0f}×{data['side_beam_width']:.0f} mm)"
                if data["side_beams"]
                else "No",
            ],
            ["IPPC", "Heat treated per IPPC for overseas export" if data["ippc"] else "No"],
            ["Total structural height", f"{total_height:.0f} mm"],
        ]
        tbl = ax_tbl.table(
            cellText=table_rows,
            colLabels=["Parameter", "Value"],
            loc="center",
            colWidths=[0.42, 0.52],
        )
        tbl.auto_set_font_size(False)
        tbl.set_fontsize(9.0)
        tbl.scale(1, 1.25)

        fig3.tight_layout(rect=[0, 0, 1, 0.95])
        pdf.savefig(fig3)
        plt.close(fig3)

    return buf.getvalue()


def generate_pdf(data: dict, output_pdf: str):
    """Combine page 1 (ReportLab vector 3D) and pages 2–3 (2D views and summary) into a PDF file."""
    pdf_p1 = generate_page1_reportlab(data)
    pdf_p23 = generate_pages23_matplotlib(data)

    writer = PdfWriter()
    for page in PdfReader(io.BytesIO(pdf_p1)).pages:
        writer.add_page(page)
    for page in PdfReader(io.BytesIO(pdf_p23)).pages:
        writer.add_page(page)

    with open(output_pdf, "wb") as f:
        writer.write(f)


def get_xml_path() -> str:
    """Return the path to the XML configuration file alongside this script."""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(script_dir, XML_FILENAME)


def load_configurations_from_xml(xml_path: str) -> list[dict]:
    """Load saved pallet configurations from an XML file."""
    if not os.path.exists(xml_path):
        return []

    tree = ET.parse(xml_path)
    root = tree.getroot()
    results = []

    for elem in root.findall("pallet"):
        name = elem.attrib.get("name", "")
        values = {}
        for child in elem:
            values[child.tag] = child.text or ""
        results.append({"name": name, "values": values})

    return results


def save_configuration_to_xml(xml_path: str, name: str, ordered_values: list[tuple[str, str]]):
    """Save a configuration to XML; raise ValueError if an identical name or setup already exists."""
    if os.path.exists(xml_path):
        tree = ET.parse(xml_path)
        root = tree.getroot()
    else:
        root = ET.Element("pallets")
        tree = ET.ElementTree(root)

    new_values_dict = {k: v for k, v in ordered_values}

    for elem in root.findall("pallet"):
        existing_name = elem.attrib.get("name", "")
        existing_values = {child.tag: (child.text or "") for child in elem}
        if existing_name == name or existing_values == new_values_dict:
            raise ValueError(f"Configuration '{name}' already exists in {XML_FILENAME}.")

    pallet_elem = ET.SubElement(root, "pallet", attrib={"name": name})
    for key, val in ordered_values:
        child = ET.SubElement(pallet_elem, key)
        child.text = val

    raw_xml = ET.tostring(root, encoding="utf-8")
    pretty_xml = minidom.parseString(raw_xml).toprettyxml(indent="  ", encoding="utf-8")
    with open(xml_path, "wb") as f:
        f.write(pretty_xml)


class PalletGUI:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Pallet Drawing & CAD Generator")
        self.root.resizable(False, False)
        center_window(self.root, 1140, 740)

        main_frame = ttk.Frame(root, padding=12)
        main_frame.pack(fill=tk.BOTH, expand=True)

        left_frame = ttk.Frame(main_frame)
        left_frame.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 14))

        right_frame = ttk.LabelFrame(main_frame, text="3D Pallet Preview", padding=8)
        right_frame.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

        ttk.Label(left_frame, text="Pallet Parameters (in mm)", font=("Segoe UI", 12, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8)
        )

        self.vars = {
            "width": tk.StringVar(value="1000"),
            "length": tk.StringVar(value="6000"),
            "board_thickness": tk.StringVar(value="22"),
            "board_width": tk.StringVar(value="95"),
            "beam_height": tk.StringVar(value="95"),
            "beam_width": tk.StringVar(value="95"),
            "target_gap": tk.StringVar(value="40"),
            "bottom_beam_count": tk.StringVar(value="4"),
            "longitudinal_beam_count": tk.StringVar(value="3"),
            "cleat_count": tk.StringVar(value="3"),
            "cleat_height": tk.StringVar(value="22"),
            "cleat_width": tk.StringVar(value="95"),
            "side_beam_height": tk.StringVar(value="95"),
            "side_beam_width": tk.StringVar(value="95"),
        }

        self.bool_vars = {
            "ippc": tk.BooleanVar(value=False),
            "bottom_cleat": tk.BooleanVar(value=False),
            "side_beams": tk.BooleanVar(value=False),
            "offset_from_ends": tk.BooleanVar(value=False),
        }

        r = 1
        numeric_fields = [
            ("Pallet width [mm] (default 1000):", "width"),
            ("Pallet length [mm] (default 6000):", "length"),
            ("Board thickness [mm] (default 22):", "board_thickness"),
            ("Board width [mm] (default 95):", "board_width"),
            ("Beam height [mm] (default 95):", "beam_height"),
            ("Beam width [mm] (default 95):", "beam_width"),
            ("Approx. gap between boards [mm] (default 40):", "target_gap"),
            ("Number of bottom beams (default 4):", "bottom_beam_count"),
            ("Number of longitudinal beams (default 3):", "longitudinal_beam_count"),
        ]

        for label_text, key in numeric_fields:
            ttk.Label(left_frame, text=label_text).grid(row=r, column=0, sticky="w", pady=3, padx=(0, 8))
            ttk.Entry(left_frame, textvariable=self.vars[key], width=14).grid(row=r, column=1, sticky="e", pady=3)
            r += 1

        ttk.Checkbutton(left_frame, text="IPPC", variable=self.bool_vars["ippc"]).grid(
            row=r, column=0, columnspan=2, sticky="w", pady=(5, 2)
        )
        r += 1

        ttk.Checkbutton(left_frame, text="Bottom cleat", variable=self.bool_vars["bottom_cleat"]).grid(
            row=r, column=0, columnspan=2, sticky="w", pady=(5, 2)
        )
        r += 1
        for label_text, key in [
            ("Number of cleats (default 3):", "cleat_count"),
            ("Cleat height [mm] (default 22):", "cleat_height"),
            ("Cleat width [mm] (default 95):", "cleat_width"),
        ]:
            ttk.Label(left_frame, text="    " + label_text).grid(row=r, column=0, sticky="w", pady=2, padx=(0, 8))
            ttk.Entry(left_frame, textvariable=self.vars[key], width=14).grid(row=r, column=1, sticky="e", pady=2)
            r += 1

        ttk.Checkbutton(left_frame, text="Side beams", variable=self.bool_vars["side_beams"]).grid(
            row=r, column=0, columnspan=2, sticky="w", pady=(5, 2)
        )
        r += 1
        for label_text, key in [
            ("Side beam height [mm] (default 95):", "side_beam_height"),
            ("Side beam width [mm] (default 95):", "side_beam_width"),
        ]:
            ttk.Label(left_frame, text="    " + label_text).grid(row=r, column=0, sticky="w", pady=2, padx=(0, 8))
            ttk.Entry(left_frame, textvariable=self.vars[key], width=14).grid(row=r, column=1, sticky="e", pady=2)
            r += 1

        ttk.Checkbutton(left_frame, text="Offset from pallet ends", variable=self.bool_vars["offset_from_ends"]).grid(
            row=r, column=0, columnspan=2, sticky="w", pady=(5, 8)
        )
        r += 1

        btn_frame1 = ttk.Frame(left_frame)
        btn_frame1.grid(row=r, column=0, columnspan=2, sticky="ew", pady=(6, 5))
        ttk.Button(btn_frame1, text="Calculate preview", command=self.calculate_preview).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(btn_frame1, text="Generate PDF", command=self.save_pdf).pack(side=tk.RIGHT)
        r += 1

        btn_frame2 = ttk.Frame(left_frame)
        btn_frame2.grid(row=r, column=0, columnspan=2, sticky="ew", pady=(2, 5))
        ttk.Button(btn_frame2, text="Save to XML", command=self.save_to_xml).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(btn_frame2, text="Load from XML", command=self.open_load_xml_window).pack(side=tk.RIGHT)
        r += 1

        btn_frame3 = ttk.Frame(left_frame)
        btn_frame3.grid(row=r, column=0, columnspan=2, sticky="ew", pady=(2, 0))
        ttk.Button(btn_frame3, text="Export to STP", command=self.save_stp).pack(side=tk.LEFT)

        self.canvas = tk.Canvas(
            right_frame, width=620, height=660, bg="#FFFFFF", highlightthickness=1, highlightbackground="#CBD5E1"
        )
        self.canvas.pack(fill=tk.BOTH, expand=True)

    def _read_and_calculate(self):
        try:
            width = float(self.vars["width"].get().replace(",", "."))
            length = float(self.vars["length"].get().replace(",", "."))
            board_thickness = float(self.vars["board_thickness"].get().replace(",", "."))
            board_width = float(self.vars["board_width"].get().replace(",", "."))
            beam_height = float(self.vars["beam_height"].get().replace(",", "."))
            beam_width = float(self.vars["beam_width"].get().replace(",", "."))
            target_gap = float(self.vars["target_gap"].get().replace(",", "."))
            bottom_beam_count = int(float(self.vars["bottom_beam_count"].get().replace(",", ".")))
            longitudinal_beam_count = int(float(self.vars["longitudinal_beam_count"].get().replace(",", ".")))
            cleat_count = int(float(self.vars["cleat_count"].get().replace(",", ".")))
            cleat_height = float(self.vars["cleat_height"].get().replace(",", "."))
            cleat_width = float(self.vars["cleat_width"].get().replace(",", "."))
            side_beam_height = float(self.vars["side_beam_height"].get().replace(",", "."))
            side_beam_width = float(self.vars["side_beam_width"].get().replace(",", "."))
        except ValueError:
            raise ValueError("All numeric inputs must be valid numbers.")

        return calculate_pallet(
            width=width,
            length=length,
            board_thickness=board_thickness,
            board_width=board_width,
            beam_height=beam_height,
            beam_width=beam_width,
            target_gap=target_gap,
            bottom_beam_count=bottom_beam_count,
            longitudinal_beam_count=longitudinal_beam_count,
            ippc=self.bool_vars["ippc"].get(),
            bottom_cleat=self.bool_vars["bottom_cleat"].get(),
            cleat_count=cleat_count,
            cleat_height=cleat_height,
            cleat_width=cleat_width,
            side_beams=self.bool_vars["side_beams"].get(),
            side_beam_height=side_beam_height,
            side_beam_width=side_beam_width,
            offset_from_ends=self.bool_vars["offset_from_ends"].get(),
        )

    def _draw_3d_preview(self, data: dict):
        """Render an isometric 3D preview of the pallet onto the right-hand tk.Canvas."""
        self.canvas.delete("all")
        self.canvas.update_idletasks()
        cw = max(200, self.canvas.winfo_width())
        ch = max(200, self.canvas.winfo_height())

        W = data["width"]
        L = data["length"]
        tp = data["board_thickness"]
        hh = data["beam_height"]

        z_bottom = data["cleat_height"] if data["bottom_cleat"] else 0.0
        z_long = z_bottom + hh
        z_boards = z_long + hh

        max_top_z = z_boards + tp
        if data["side_beams"]:
            max_top_z = max(max_top_z, z_long + hh + data["side_beam_height"])

        corners_3d = [
            (0, 0, 0),
            (W, 0, 0),
            (W, L, 0),
            (0, L, 0),
            (0, 0, max_top_z),
            (W, 0, max_top_z),
            (W, L, max_top_z),
            (0, L, max_top_z),
        ]
        iso_pts = [_iso_pt(x, y, z) for x, y, z in corners_3d]
        min_u = min(p[0] for p in iso_pts)
        max_u = max(p[0] for p in iso_pts)
        min_v = min(p[1] for p in iso_pts)
        max_v = max(p[1] for p in iso_pts)

        pad_x = 60.0
        pad_y = 70.0
        scale = min(
            (cw - 2 * pad_x) / max(1.0, max_u - min_u),
            (ch - 2 * pad_y) / max(1.0, max_v - min_v),
        )

        center_u = (min_u + max_u) / 2.0
        center_v = (min_v + max_v) / 2.0
        target_x = cw / 2.0
        target_y = ch / 2.0 + 10.0

        def tr(u, v):
            return target_x + (u - center_u) * scale, target_y - (v - center_v) * scale

        self.canvas.create_text(
            cw / 2.0,
            24,
            text=_build_pdf_title(data),
            font=("Segoe UI", 10 if data["ippc"] else 11, "bold"),
            fill="#111111",
        )

        def draw_poly(body, fill_col, width=1.0):
            coords = [coord for pt in body for coord in pt]
            self.canvas.create_polygon(coords, fill=fill_col, outline="#3D3412", width=width)

        for x0, y0, z0, dx, dy, dz, c_top, c_fx, c_ry, _ in _get_3d_boxes(data):
            p000 = tr(*_iso_pt(x0, y0, z0))
            p100 = tr(*_iso_pt(x0 + dx, y0, z0))
            p110 = tr(*_iso_pt(x0 + dx, y0 + dy, z0))
            p001 = tr(*_iso_pt(x0, y0, z0 + dz))
            p101 = tr(*_iso_pt(x0 + dx, y0, z0 + dz))
            p111 = tr(*_iso_pt(x0 + dx, y0 + dy, z0 + dz))
            p011 = tr(*_iso_pt(x0, y0 + dy, z0 + dz))

            draw_poly([p000, p100, p101, p001], c_fx)
            draw_poly([p100, p110, p111, p101], c_ry)
            draw_poly([p001, p101, p111, p011], c_top)

    def _build_xml_values(self) -> list[tuple[str, str]]:
        ordered = []
        for key, var in self.vars.items():
            ordered.append((key, var.get().strip().replace(",", ".")))
        for key, bvar in self.bool_vars.items():
            ordered.append((key, "1" if bvar.get() else "0"))
        return ordered

    def calculate_preview(self):
        try:
            d = self._read_and_calculate()
            self._draw_3d_preview(d)
        except ValueError as e:
            messagebox.showerror("Input Error", str(e))

    def save_pdf(self):
        try:
            d = self._read_and_calculate()
        except ValueError as e:
            messagebox.showerror("Input Error", str(e))
            return

        path = filedialog.asksaveasfilename(
            title="Save Pallet Drawing as PDF",
            defaultextension=".pdf",
            initialfile=f"pallet_{int(d['width'])}x{int(d['length'])}mm.pdf",
            filetypes=[("PDF files", "*.pdf")],
        )
        if not path:
            return

        try:
            generate_pdf(d, path)
            messagebox.showinfo("Done", f"PDF drawing generated successfully:\n{os.path.abspath(path)}")
        except Exception as e:
            messagebox.showerror("PDF Generation Error", str(e))

    def save_stp(self):
        try:
            d = self._read_and_calculate()
        except ValueError as e:
            messagebox.showerror("Input Error", str(e))
            return

        if not HAS_CADQUERY:
            messagebox.showerror(
                "CadQuery Missing",
                "Exporting to .stp requires the cadquery package:\n\npip install cadquery",
            )
            return

        path = filedialog.asksaveasfilename(
            title="Export 3D Pallet Model as STP",
            defaultextension=".stp",
            initialfile=f"pallet_{int(d['width'])}x{int(d['length'])}mm.stp",
            filetypes=[("STEP files", "*.stp *.step")],
        )
        if not path:
            return

        try:
            export_to_stp(d, path)
            messagebox.showinfo("Done", f"3D assembly (.stp) exported successfully:\n{os.path.abspath(path)}")
        except Exception as e:
            messagebox.showerror("STP Export Error", str(e))

    def save_to_xml(self):
        try:
            d = self._read_and_calculate()
            custom_name = simpledialog.askstring(
                "Configuration Name",
                "Enter a pallet name (will be suffixed with -widthxlength):",
                parent=self.root,
            )
            if custom_name is None:
                return
            custom_name = custom_name.strip()
            if not custom_name:
                raise ValueError("Configuration name cannot be empty.")

            full_name = f"{custom_name}-{int(d['width'])}x{int(d['length'])}"
            ordered_values = self._build_xml_values()
            xml_path = get_xml_path()
            save_configuration_to_xml(xml_path, full_name, ordered_values)
            messagebox.showinfo("Saved to XML", f"Configuration '{full_name}' saved to:\n{xml_path}")
        except ValueError as e:
            messagebox.showerror("XML Save Error", str(e))
        except Exception as e:
            messagebox.showerror("XML Error", f"Failed to save to XML:\n{e}")

    def open_load_xml_window(self):
        xml_path = get_xml_path()
        try:
            items = load_configurations_from_xml(xml_path)
        except Exception as e:
            messagebox.showerror("XML Read Error", f"Failed to read {XML_FILENAME}:\n{e}")
            return

        if not items:
            messagebox.showinfo("Empty XML", f"No saved pallets found in {XML_FILENAME}.")
            return

        win = tk.Toplevel(self.root)
        win.title("Load Configuration from XML")
        win.resizable(False, False)
        center_window(win, 440, 320)
        win.transient(self.root)
        win.grab_set()

        ttk.Label(win, text="Select a saved pallet (click to load):", font=("Segoe UI", 10, "bold")).pack(
            anchor="w", padx=12, pady=(12, 6)
        )

        list_frame = ttk.Frame(win)
        list_frame.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 10))

        scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL)
        listbox = tk.Listbox(list_frame, yscrollcommand=scrollbar.set, font=("Segoe UI", 10), selectmode=tk.SINGLE)
        scrollbar.config(command=listbox.yview)

        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        for item in items:
            listbox.insert(tk.END, item["name"])

        def apply_selection(event=None):
            sel = listbox.curselection()
            if not sel:
                return
            selected = items[sel[0]]
            for key, var in self.vars.items():
                if key in selected["values"]:
                    var.set(selected["values"][key])
            for key, bvar in self.bool_vars.items():
                if key in selected["values"]:
                    bvar.set(selected["values"][key] in ("1", "True", "true"))
            win.destroy()

        listbox.bind("<ButtonRelease-1>", apply_selection)
        listbox.bind("<Return>", apply_selection)

        ttk.Button(win, text="Close", command=win.destroy).pack(pady=(0, 10))


if __name__ == "__main__":
    root = tk.Tk()
    app = PalletGUI(root)
    root.mainloop()