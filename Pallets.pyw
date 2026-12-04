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

XML_FILENAME = "palety_konfigurace.xml"


def vycentruj_okno(okno: tk.Misc, sirka: int, vyska: int):
    """Umístí okno Tkinteru na střed obrazovky."""
    okno.update_idletasks()
    screen_w = okno.winfo_screenwidth()
    screen_h = okno.winfo_screenheight()
    x = max(0, (screen_w - sirka) // 2)
    y = max(0, (screen_h - vyska) // 2)
    okno.geometry(f"{sirka}x{vyska}+{x}+{y}")


def _registruj_font_s_diakritikou():
    """Zaregistruje TrueType font podporující českou diakritiku pro ReportLab."""
    kandidati = [
        ("DejaVu", "DejaVuSans.ttf"),
        ("DejaVu-Bold", "DejaVuSans-Bold.ttf"),
        ("Arial", "C:/Windows/Fonts/arial.ttf"),
        ("Arial-Bold", "C:/Windows/Fonts/arialbd.ttf"),
        ("DejaVu", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        ("DejaVu-Bold", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ]
    nactene = {}
    for nazev, cesta in kandidati:
        if nazev not in nactene and os.path.exists(cesta):
            try:
                pdfmetrics.registerFont(TTFont(nazev, cesta))
                nactene[nazev] = True
            except Exception:
                pass
    if "DejaVu" in nactene and "DejaVu-Bold" in nactene:
        return "DejaVu", "DejaVu-Bold"
    if "Arial" in nactene and "Arial-Bold" in nactene:
        return "Arial", "Arial-Bold"
    return "Helvetica", "Helvetica-Bold"


FONT_REGULAR, FONT_BOLD = _registruj_font_s_diakritikou()


def vypocitej_paletu(
    sirka: float,
    delka: float,
    prkno_tloustka: float,
    prkno_sirka: float,
    hranol_vyska: float,
    hranol_sirka: float,
    mezera_zadana: float,
    pocet_spodnich: int,
    pocet_podelnych: int,
    ippc: bool = False,
    dolni_svlak: bool = False,
    pocet_svlaku: int = 3,
    svlak_vyska: float = 22.0,
    svlak_sirka: float = 95.0,
    bocni_hranoly: bool = False,
    bocni_hranol_vyska: float = 95.0,
    bocni_hranol_sirka: float = 95.0,
    odsadit_okraje: bool = False,
):
    """Vypočítá přesné polohy prken, bočních hranolů, svlaků, spodních a podélných hranolů v mm."""
    if sirka <= 0 or delka <= 0:
        raise ValueError("Šířka a délka palety musí být kladné.")
    if sirka > 2700 or delka > 13600:
        raise ValueError("Rozměry přesahují maximální uvažovaný rozměr kamionu (13600 × 2700 mm).")
    if prkno_sirka <= 0 or prkno_tloustka <= 0 or hranol_sirka <= 0 or hranol_vyska <= 0:
        raise ValueError("Rozměry prken a hranolů musí být kladné.")
    if pocet_spodnich < 1 or pocet_podelnych < 1:
        raise ValueError("Počet spodních i podélných hranolů musí být alespoň 1.")
    if dolni_svlak and (pocet_svlaku < 1 or svlak_vyska <= 0 or svlak_sirka <= 0):
        raise ValueError("Parametry dolního svlaku musí být kladné.")
    if bocni_hranoly and (bocni_hranol_vyska <= 0 or bocni_hranol_sirka <= 0):
        raise ValueError("Rozměry bočního hranolu musí být kladné.")

    mezera_ref = max(0.0, mezera_zadana)
    krok_zadany = prkno_sirka + mezera_ref
    pocet_prken_celkem = max(2, int(math.floor((delka + mezera_ref) / krok_zadany)))

    while pocet_prken_celkem > 2 and (delka - pocet_prken_celkem * prkno_sirka) / (pocet_prken_celkem - 1) < 0:
        pocet_prken_celkem -= 1

    if bocni_hranoly:
        pocet_prken = max(0, pocet_prken_celkem - 2)
        y_prvni_bocni = 0.0
        y_posledni_bocni = max(0.0, delka - bocni_hranol_sirka)

        if pocet_prken > 0:
            vnitrni_zacatek = bocni_hranol_sirka
            vnitrni_konec = max(vnitrni_zacatek, delka - bocni_hranol_sirka)
            dostupna_delka = max(0.0, vnitrni_konec - vnitrni_zacatek)
            pocet_mezer = pocet_prken + 1
            mezera_skutecna = max(0.0, (dostupna_delka - pocet_prken * prkno_sirka) / pocet_mezer)
            pozice_prken = [
                vnitrni_zacatek + mezera_skutecna + i * (prkno_sirka + mezera_skutecna)
                for i in range(pocet_prken)
            ]
        else:
            mezera_skutecna = max(0.0, delka - 2 * bocni_hranol_sirka)
            pozice_prken = []
    else:
        y_prvni_bocni = None
        y_posledni_bocni = None
        pocet_prken = pocet_prken_celkem
        mezera_skutecna = (delka - pocet_prken * prkno_sirka) / (pocet_prken - 1)
        pozice_prken = [i * (prkno_sirka + mezera_skutecna) for i in range(pocet_prken)]

    if odsadit_okraje:
        odsazeni = bocni_hranol_sirka if bocni_hranoly else prkno_sirka
        odsazeni = min(odsazeni, max(0.0, (delka - hranol_sirka) / 2.0))
    else:
        odsazeni = 0.0

    y_start = odsazeni
    y_end = max(y_start, delka - odsazeni - hranol_sirka)

    if pocet_spodnich == 1:
        y_pricne = [(y_start + y_end) / 2.0]
    else:
        roztec_spodnich = (y_end - y_start) / (pocet_spodnich - 1)
        y_pricne = [y_start + i * roztec_spodnich for i in range(pocet_spodnich)]

    if pocet_podelnych == 1:
        x_podelne = [max(0.0, (sirka - hranol_sirka) / 2.0)]
    else:
        max_x = max(0.0, sirka - hranol_sirka)
        roztec_podelnych = max_x / (pocet_podelnych - 1)
        x_podelne = [i * roztec_podelnych for i in range(pocet_podelnych)]

    svetle_mezery_podelne = [
        max(0.0, (x_podelne[i + 1] - x_podelne[i]) - hranol_sirka)
        for i in range(len(x_podelne) - 1)
    ]

    if dolni_svlak:
        svlak_y0 = odsazeni
        svlak_delka = max(1.0, delka - 2.0 * odsazeni)
        if pocet_svlaku == 1:
            x_svlaky = [max(0.0, (sirka - svlak_sirka) / 2.0)]
        else:
            max_xs = max(0.0, sirka - svlak_sirka)
            roztec_svlaku = max_xs / (pocet_svlaku - 1)
            x_svlaky = [i * roztec_svlaku for i in range(pocet_svlaku)]
    else:
        svlak_y0 = 0.0
        svlak_delka = delka
        x_svlaky = []

    return {
        "sirka": sirka,
        "delka": delka,
        "prkno_tloustka": prkno_tloustka,
        "prkno_sirka": prkno_sirka,
        "hranol_vyska": hranol_vyska,
        "hranol_sirka": hranol_sirka,
        "mezera_zadana": mezera_zadana,
        "mezera_skutecna": mezera_skutecna,
        "pocet_prken": pocet_prken,
        "pozice_prken": pozice_prken,
        "y_pricne": y_pricne,
        "odsazeni": odsazeni,
        "pocet_podelnych": pocet_podelnych,
        "x_podelne": x_podelne,
        "svetle_mezery_podelne": svetle_mezery_podelne,
        "ippc": ippc,
        "dolni_svlak": dolni_svlak,
        "pocet_svlaku": len(x_svlaky),
        "x_svlaky": x_svlaky,
        "svlak_y0": svlak_y0,
        "svlak_delka": svlak_delka,
        "svlak_vyska": svlak_vyska,
        "svlak_sirka": svlak_sirka,
        "bocni_hranoly": bocni_hranoly,
        "bocni_hranol_vyska": bocni_hranol_vyska,
        "bocni_hranol_sirka": bocni_hranol_sirka,
        "y_prvni_bocni": y_prvni_bocni,
        "y_posledni_bocni": y_posledni_bocni,
        "odsadit_okraje": odsadit_okraje,
    }


def _sestav_hlavicku_pdf(data: dict) -> str:
    base = f"Paleta {data['sirka']:.0f} × {data['delka']:.0f} mm"
    if data.get("ippc"):
        return f"{base} - Tepelně ošetřeno dle IPPC pro zámořský vývoz"
    return base


def _iso_pt(x, y, z):
    ang_x = math.radians(-16.0)
    ang_y = math.radians(24.0)
    u = x * math.cos(ang_x) + y * math.cos(ang_y)
    v = x * math.sin(ang_x) + y * math.sin(ang_y) + z
    return u, v


def _ziskej_3d_prvky_s_nazvy(data: dict):
    """Vrátí seznam pojmenovaných 3D kvádrů (nazev, x0, y0, z0, dx, dy, dz, col_top, col_front_x, col_right_y, lw)."""
    W = data["sirka"]
    L = data["delka"]
    tp = data["prkno_tloustka"]
    wp = data["prkno_sirka"]
    hh = data["hranol_vyska"]
    wh = data["hranol_sirka"]

    z_svlak = 0.0
    z_pric = data["svlak_vyska"] if data["dolni_svlak"] else 0.0
    z_podel = z_pric + hh
    z_prkna = z_podel + hh

    prvky = []

    if data["dolni_svlak"]:
        for idx, xs in enumerate(sorted(data["x_svlaky"]), start=1):
            prvky.append(
                (
                    f"Dolni_svlak_{idx:02d}",
                    xs,
                    data["svlak_y0"],
                    z_svlak,
                    data["svlak_sirka"],
                    data["svlak_delka"],
                    data["svlak_vyska"],
                    "#B89E48",
                    "#A38936",
                    "#8E7528",
                    0.42,
                )
            )

    for idx, yp in enumerate(sorted(data["y_pricne"], reverse=True), start=1):
        prvky.append(
            (
                f"Spodni_hranol_{idx:02d}",
                0.0,
                yp,
                z_pric,
                W,
                wh,
                hh,
                "#D6BE68",
                "#C4AA52",
                "#AD933E",
                0.45,
            )
        )

    for idx, xp in enumerate(sorted(data["x_podelne"]), start=1):
        prvky.append(
            (
                f"Podelny_hranol_{idx:02d}",
                xp,
                0.0,
                z_podel,
                wh,
                L,
                hh,
                "#EFE09A",
                "#DFC872",
                "#C7AF58",
                0.45,
            )
        )

    vrchni_prvky = []
    if data["bocni_hranoly"]:
        vrchni_prvky.append(
            (
                "Bocni_hranol_01",
                data["y_prvni_bocni"],
                data["bocni_hranol_sirka"],
                data["bocni_hranol_vyska"],
                z_podel + hh,
                "#E8CE72",
                "#D2B658",
                "#B99D42",
                0.5,
            )
        )
        vrchni_prvky.append(
            (
                "Bocni_hranol_02",
                data["y_posledni_bocni"],
                data["bocni_hranol_sirka"],
                data["bocni_hranol_vyska"],
                z_podel + hh,
                "#E8CE72",
                "#D2B658",
                "#B99D42",
                0.5,
            )
        )
    for idx, y_prkno in enumerate(data["pozice_prken"], start=1):
        vrchni_prvky.append(
            (
                f"Prkno_{idx:02d}",
                y_prkno,
                wp,
                tp,
                z_prkna,
                "#FFF2B8",
                "#EEDB8E",
                "#D4BF6E",
                0.4,
            )
        )

    for nazev, y_pos, dy_val, dz_val, z_base, c_top, c_fx, c_ry, lw_val in sorted(
        vrchni_prvky, key=lambda item: item[1], reverse=True
    ):
        prvky.append((nazev, 0.0, y_pos, z_base, W, dy_val, dz_val, c_top, c_fx, c_ry, lw_val))

    return prvky


def _ziskej_3d_kvadry(data: dict):
    """Vrátí seznam 3D kvádrů (x0, y0, z0, dx, dy, dz, col_top, col_front_x, col_right_y, lw) v pořadí kreslení."""
    return [item[1:] for item in _ziskej_3d_prvky_s_nazvy(data)]


def exportuj_do_stp(data: dict, vystupni_stp: str):
    """Vygeneruje 3D CAD sestavu palety ve formátu STEP (.stp) se samostatnými díly pomocí CadQuery."""
    if not HAS_CADQUERY or cq is None:
        raise RuntimeError(
            "Knihovna 'cadquery' není nainstalována. Nainstalujte ji příkazem: pip install cadquery"
        )

    sestava = cq.Assembly(name=f"Paleta_{int(data['sirka'])}x{int(data['delka'])}")
    pocet_dilu = 0

    for nazev, x0, y0, z0, dx, dy, dz, *_ in _ziskej_3d_prvky_s_nazvy(data):
        if dx <= 0 or dy <= 0 or dz <= 0:
            continue
        dil = (
            cq.Workplane("XY")
            .box(float(dx), float(dy), float(dz), centered=False)
            .translate((float(x0), float(y0), float(z0)))
        )
        sestava.add(dil, name=nazev)
        pocet_dilu += 1

    if pocet_dilu == 0:
        raise ValueError("Model palety neobsahuje žádné prvky k exportu.")

    sestava.save(vystupni_stp, "STEP")


def _kresli_polygon_rl(c: canvas.Canvas, body, fill_hex, stroke_hex="#3D3412", lw=0.45):
    p = c.beginPath()
    p.moveTo(body[0][0], body[0][1])
    for bx, by in body[1:]:
        p.lineTo(bx, by)
    p.close()
    c.setFillColor(colors.HexColor(fill_hex))
    c.setStrokeColor(colors.HexColor(stroke_hex))
    c.setLineWidth(lw)
    c.drawPath(p, fill=1, stroke=1)


def _kresli_kvadr_rl(c: canvas.Canvas, x0, y0, z0, dx, dy, dz, col_top, col_front_x, col_right_y, tr, lw=0.45):
    p000 = tr(*_iso_pt(x0, y0, z0))
    p100 = tr(*_iso_pt(x0 + dx, y0, z0))
    p110 = tr(*_iso_pt(x0 + dx, y0 + dy, z0))
    p001 = tr(*_iso_pt(x0, y0, z0 + dz))
    p101 = tr(*_iso_pt(x0 + dx, y0, z0 + dz))
    p111 = tr(*_iso_pt(x0 + dx, y0 + dy, z0 + dz))
    p011 = tr(*_iso_pt(x0, y0 + dy, z0 + dz))

    _kresli_polygon_rl(c, [p000, p100, p101, p001], col_front_x, lw=lw)
    _kresli_polygon_rl(c, [p100, p110, p111, p101], col_right_y, lw=lw)
    _kresli_polygon_rl(c, [p001, p101, p111, p011], col_top, lw=lw)


def _kresli_sipku_rl(c: canvas.Canvas, x1, y1, x2, y2, oboustranna=True, velikost=4.5):
    c.setStrokeColor(colors.HexColor("#111111"))
    c.setFillColor(colors.HexColor("#111111"))
    c.setLineWidth(0.75)
    c.line(x1, y1, x2, y2)

    ang = math.atan2(y2 - y1, x2 - x1)
    for px, py, s in [(x2, y2, 1.0)] + ([(x1, y1, -1.0)] if oboustranna else []):
        a1 = ang + math.pi - 0.38 if s > 0 else ang - 0.38
        a2 = ang + math.pi + 0.38 if s > 0 else ang + 0.38
        p = c.beginPath()
        p.moveTo(px, py)
        p.lineTo(px + velikost * math.cos(a1), py + velikost * math.sin(a1))
        p.lineTo(px + velikost * math.cos(a2), py + velikost * math.sin(a2))
        p.close()
        c.drawPath(p, fill=1, stroke=0)


def generuj_stranu1_reportlab(data: dict) -> bytes:
    """Vygeneruje 1. stranu PDF pomocí ReportLabu: čistý vektorový 3D pohled s kótami."""
    buf = io.BytesIO()
    page_w, page_h = landscape(A4)
    c = canvas.Canvas(buf, pagesize=(page_w, page_h))

    W = data["sirka"]
    L = data["delka"]
    tp = data["prkno_tloustka"]
    wp = data["prkno_sirka"]
    hh = data["hranol_vyska"]
    g = data["mezera_skutecna"]

    z_pric = data["svlak_vyska"] if data["dolni_svlak"] else 0.0
    z_podel = z_pric + hh
    z_prkna = z_podel + hh

    max_top_z = z_prkna + tp
    if data["bocni_hranoly"]:
        max_top_z = max(max_top_z, z_podel + hh + data["bocni_hranol_vyska"])

    c.setFont(FONT_BOLD, 12 if data["ippc"] else 15)
    c.setFillColor(colors.HexColor("#111111"))
    c.drawCentredString(page_w / 2.0, page_h - 36, _sestav_hlavicku_pdf(data))

    rohy_3d = [
        (0, 0, 0),
        (W, 0, 0),
        (W, L, 0),
        (0, L, 0),
        (0, 0, max_top_z),
        (W, 0, max_top_z),
        (W, L, max_top_z),
        (0, L, max_top_z),
    ]
    iso_pts = [_iso_pt(x, y, z) for x, y, z in rohy_3d]
    min_u = min(p[0] for p in iso_pts)
    max_u = max(p[0] for p in iso_pts)
    min_v = min(p[1] for p in iso_pts)
    max_v = max(p[1] for p in iso_pts)

    kreslici_w = page_w - 140
    kreslici_h = page_h - 140
    scale = min(kreslici_w / max(1.0, max_u - min_u), kreslici_h / max(1.0, max_v - min_v))

    stred_u = (min_u + max_u) / 2.0
    stred_v = (min_v + max_v) / 2.0
    cil_x = page_w / 2.0 - 10
    cil_y = page_h / 2.0 + 4

    def tr(u, v):
        return cil_x + (u - stred_u) * scale, cil_y + (v - stred_v) * scale

    for x0, y0, z0, dx, dy, dz, c_top, c_fx, c_ry, lw_val in _ziskej_3d_kvadry(data):
        _kresli_kvadr_rl(c, x0, y0, z0, dx, dy, dz, c_top, c_fx, c_ry, tr=tr, lw=lw_val)

    s_p1 = tr(*_iso_pt(0.0, 0.0, 0.0))
    s_p2 = tr(*_iso_pt(W, 0.0, 0.0))
    off_s_x, off_s_y = -10.0, -34.0
    c.setStrokeColor(colors.HexColor("#222222"))
    c.setLineWidth(0.55)
    c.line(s_p1[0], s_p1[1], s_p1[0] + off_s_x, s_p1[1] + off_s_y - 5)
    c.line(s_p2[0], s_p2[1], s_p2[0] + off_s_x, s_p2[1] + off_s_y - 5)
    _kresli_sipku_rl(c, s_p1[0] + off_s_x, s_p1[1] + off_s_y, s_p2[0] + off_s_x, s_p2[1] + off_s_y)

    c.saveState()
    c.translate((s_p1[0] + s_p2[0]) / 2.0 + off_s_x, (s_p1[1] + s_p2[1]) / 2.0 + off_s_y + 5)
    c.rotate(-16.0)
    c.setFont(FONT_BOLD, 9)
    c.drawCentredString(0, 0, f"Šířka = {W:.0f} mm")
    c.restoreState()

    d_p1 = tr(*_iso_pt(W, 0.0, 0.0))
    d_p2 = tr(*_iso_pt(W, L, 0.0))
    off_d_x, off_d_y = 26.0, -28.0
    c.setLineWidth(0.55)
    c.line(d_p1[0], d_p1[1], d_p1[0] + off_d_x + 4, d_p1[1] + off_d_y - 4)
    c.line(d_p2[0], d_p2[1], d_p2[0] + off_d_x + 4, d_p2[1] + off_d_y - 4)
    _kresli_sipku_rl(c, d_p1[0] + off_d_x, d_p1[1] + off_d_y, d_p2[0] + off_d_x, d_p2[1] + off_d_y)

    c.saveState()
    c.translate((d_p1[0] + d_p2[0]) / 2.0 + off_d_x - 3, (d_p1[1] + d_p2[1]) / 2.0 + off_d_y + 6)
    c.rotate(24.0)
    c.setFont(FONT_BOLD, 9)
    c.drawCentredString(0, 0, f"Délka = {L:.0f} mm")
    c.restoreState()

    if len(data["pozice_prken"]) >= 2:
        m1 = tr(*_iso_pt(W, data["pozice_prken"][0] + wp, z_prkna + tp))
        m2 = tr(*_iso_pt(W, data["pozice_prken"][1], z_prkna + tp))
        ox, oy = 18.0, -14.0
        c.setLineWidth(0.5)
        c.line(m1[0], m1[1], m1[0] + ox + 4, m1[1] + oy - 3)
        c.line(m2[0], m2[1], m2[0] + ox + 4, m2[1] + oy - 3)
        c.setFont(FONT_BOLD, 8)
        c.drawString(m2[0] + ox + 7, m2[1] + oy - 4, f"~{g:.1f} mm")

    c.showPage()
    c.save()
    return buf.getvalue()


def pridej_kotu_2d(ax, p1, p2, text, offset=80.0, horizontal=True, fontsize=8.5, text_above=True):
    """Nakreslí čistou technickou kótu mezi body p1 a p2."""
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


def pridej_malou_kotu_vodorovne(ax, x_left, x_right, y_ref, offset, text, fontsize=7.5):
    """Kóta pro malé mezery, kde se šipky dovnitř nevejdou — používá vnější odkazové šipky."""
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


def pridej_popis_prvku(ax, bod_na_prvku, bod_textu, text, fontsize=7.8, color="#1E3A8A"):
    """Vede odkazovou čáru od konkrétního prkna nebo hranolu k popisu rozměru."""
    ax.annotate(
        text,
        xy=bod_na_prvku,
        xytext=bod_textu,
        fontsize=fontsize,
        fontweight="bold",
        color=color,
        ha="center",
        va="center",
        bbox=dict(boxstyle="round,pad=0.22", fc="#FFFDF5", ec=color, lw=0.75),
        arrowprops=dict(arrowstyle="->", color=color, lw=0.9, shrinkA=0, shrinkB=1),
    )


def generuj_strany23_matplotlib(data: dict) -> bytes:
    """Vygeneruje strany 2 a 3 (půdorys, bokorys, čelní pohled a souhrnnou tabulku)."""
    buf = io.BytesIO()
    W = data["sirka"]
    L = data["delka"]
    tp = data["prkno_tloustka"]
    wp = data["prkno_sirka"]
    hh = data["hranol_vyska"]
    wh = data["hranol_sirka"]
    g = data["mezera_skutecna"]
    nazev_palety = _sestav_hlavicku_pdf(data)
    title_fontsize = 11.5 if data["ippc"] else 14

    z_svlak = 0.0
    z_pric = data["svlak_vyska"] if data["dolni_svlak"] else 0.0
    z_podel = z_pric + hh
    z_prkna = z_podel + hh

    celkova_vyska = z_prkna + tp
    if data["bocni_hranoly"]:
        celkova_vyska = max(celkova_vyska, z_podel + hh + data["bocni_hranol_vyska"])

    mezery_str = (
        ", ".join(f"~{m:.0f} mm" for m in data["svetle_mezery_podelne"])
        if data["svetle_mezery_podelne"]
        else "—"
    )

    with PdfPages(buf) as pdf:
        fig2, (ax_top, ax_side) = plt.subplots(
            2, 1, figsize=(11.69, 8.27), gridspec_kw={"height_ratios": [1.05, 1.1]}
        )
        fig2.suptitle(nazev_palety, fontsize=title_fontsize, fontweight="bold")

        for xp in data["x_podelne"]:
            ax_top.add_patch(
                Rectangle(
                    (0, xp),
                    L,
                    wh,
                    facecolor="#D6C278",
                    edgecolor="#7A6A2E",
                    linestyle="--",
                    linewidth=0.8,
                    alpha=0.55,
                )
            )

        if data["bocni_hranoly"]:
            ax_top.add_patch(
                Rectangle(
                    (data["y_prvni_bocni"], 0),
                    data["bocni_hranol_sirka"],
                    W,
                    facecolor="#E8CE72",
                    edgecolor="#3B3212",
                    linewidth=0.9,
                )
            )
            ax_top.add_patch(
                Rectangle(
                    (data["y_posledni_bocni"], 0),
                    data["bocni_hranol_sirka"],
                    W,
                    facecolor="#E8CE72",
                    edgecolor="#3B3212",
                    linewidth=0.9,
                )
            )

        for x_prkno in data["pozice_prken"]:
            ax_top.add_patch(
                Rectangle(
                    (x_prkno, 0),
                    wp,
                    W,
                    facecolor="#F5E6A3",
                    edgecolor="#4A3F16",
                    linewidth=0.65,
                )
            )

        pridej_kotu_2d(ax_top, (0, W), (L, W), f"Délka = {L:.0f} mm", offset=max(85.0, W * 0.12), horizontal=True)
        pridej_kotu_2d(ax_top, (L, 0), (L, W), f"Šířka = {W:.0f} mm", offset=max(110.0, L * 0.025), horizontal=False)

        if len(data["pozice_prken"]) >= 2:
            m_left = data["pozice_prken"][0] + wp
            m_right = data["pozice_prken"][1]
            if (m_right - m_left) < max(90.0, L * 0.015):
                pridej_malou_kotu_vodorovne(
                    ax_top,
                    m_left,
                    m_right,
                    y_ref=W * 0.5,
                    offset=W * 0.22,
                    text=f"mezera ~{g:.1f} mm",
                    fontsize=7.5,
                )
            else:
                pridej_kotu_2d(
                    ax_top,
                    (m_left, W * 0.5),
                    (m_right, W * 0.5),
                    f"mezera ~{g:.1f} mm",
                    offset=W * 0.22,
                    horizontal=True,
                    fontsize=7.5,
                )

        if data["pozice_prken"]:
            p0_x = data["pozice_prken"][0]
            p1_x = p0_x + wp
            off_prkno = -max(95.0, W * 0.14)
            pridej_malou_kotu_vodorovne(
                ax_top,
                p0_x,
                p1_x,
                y_ref=0.0,
                offset=off_prkno,
                text=f"prkno {wp:.0f} mm",
                fontsize=7.5,
            )

        ax_top.set_xlim(-max(160.0, L * 0.035), L + max(260.0, L * 0.06))
        ax_top.set_ylim(-max(235.0, W * 0.36), W + max(220.0, W * 0.30))
        ax_top.set_aspect("equal", adjustable="box")
        ax_top.axis("off")

        if data["dolni_svlak"]:
            ax_side.add_patch(
                Rectangle(
                    (data["svlak_y0"], z_svlak),
                    data["svlak_delka"],
                    data["svlak_vyska"],
                    facecolor="#B89E48",
                    edgecolor="#3B3212",
                    linewidth=0.8,
                )
            )

        for yp in data["y_pricne"]:
            ax_side.add_patch(
                Rectangle(
                    (yp, z_pric),
                    wh,
                    hh,
                    facecolor="#C9B058",
                    edgecolor="#3B3212",
                    linewidth=0.9,
                )
            )

        ax_side.add_patch(
            Rectangle(
                (0, z_podel),
                L,
                hh,
                facecolor="#E5D17E",
                edgecolor="#4A3F16",
                linewidth=0.8,
            )
        )

        if data["bocni_hranoly"]:
            ax_side.add_patch(
                Rectangle(
                    (data["y_prvni_bocni"], z_podel + hh),
                    data["bocni_hranol_sirka"],
                    data["bocni_hranol_vyska"],
                    facecolor="#E8CE72",
                    edgecolor="#3B3212",
                    linewidth=0.9,
                )
            )
            ax_side.add_patch(
                Rectangle(
                    (data["y_posledni_bocni"], z_podel + hh),
                    data["bocni_hranol_sirka"],
                    data["bocni_hranol_vyska"],
                    facecolor="#E8CE72",
                    edgecolor="#3B3212",
                    linewidth=0.9,
                )
            )

        for x_prkno in data["pozice_prken"]:
            ax_side.add_patch(
                Rectangle(
                    (x_prkno, z_prkna),
                    wp,
                    tp,
                    facecolor="#F7E9AC",
                    edgecolor="#4A3F16",
                    linewidth=0.65,
                )
            )

        if len(data["y_pricne"]) >= 2:
            kota_y_ref = celkova_vyska + max(55.0, celkova_vyska * 0.30)
            for i in range(len(data["y_pricne"]) - 1):
                y_levy = data["y_pricne"][i] + wh
                y_pravy = data["y_pricne"][i + 1]
                roztec_spodni = max(0.0, y_pravy - y_levy)
                pridej_kotu_2d(
                    ax_side,
                    (y_levy, kota_y_ref),
                    (y_pravy, kota_y_ref),
                    f"{roztec_spodni:.0f} mm",
                    offset=max(45.0, celkova_vyska * 0.25),
                    horizontal=True,
                    fontsize=7.5,
                    text_above=True,
                )
                ax_side.plot(
                    [y_levy, y_levy],
                    [z_pric + hh, kota_y_ref + max(45.0, celkova_vyska * 0.25)],
                    color="#222222",
                    lw=0.6,
                    ls="--",
                )
                ax_side.plot(
                    [y_pravy, y_pravy],
                    [z_pric + hh, kota_y_ref + max(45.0, celkova_vyska * 0.25)],
                    color="#222222",
                    lw=0.6,
                    ls="--",
                )

        pridej_kotu_2d(
            ax_side,
            (L, 0),
            (L, celkova_vyska),
            f"Celková výška {celkova_vyska:.0f} mm",
            offset=max(110.0, L * 0.025),
            horizontal=False,
            fontsize=8.0,
        )
        pridej_kotu_2d(
            ax_side,
            (0, 0),
            (L, 0),
            f"Délka = {L:.0f} mm",
            offset=-max(145.0, celkova_vyska * 0.75),
            horizontal=True,
            text_above=False,
        )

        first_yp = data["y_pricne"][0]
        pridej_popis_prvku(
            ax_side,
            (first_yp + wh / 2.0, z_pric + hh / 2.0),
            (max(420.0, L * 0.08), -max(70.0, celkova_vyska * 0.36)),
            f"Spodní hranol {hh:.0f}×{wh:.0f} mm",
            fontsize=7.5,
        )

        pridej_popis_prvku(
            ax_side,
            (L * 0.5, z_podel + hh * 0.5),
            (L * 0.5, z_podel + hh * 0.5),
            f"Podélný hranol {hh:.0f}×{wh:.0f} mm",
            fontsize=7.5,
        )

        if data["pozice_prken"]:
            first_prkno_x = data["pozice_prken"][0]
            pridej_popis_prvku(
                ax_side,
                (first_prkno_x + wp / 2.0, z_prkna + tp / 2.0),
                (max(520.0, L * 0.10), celkova_vyska + max(25.0, celkova_vyska * 0.14)),
                f"Prkno {tp:.0f}×{wp:.0f} mm",
                fontsize=7.5,
            )

        if data["bocni_hranoly"]:
            pridej_popis_prvku(
                ax_side,
                (
                    data["y_prvni_bocni"] + data["bocni_hranol_sirka"] / 2.0,
                    z_podel + hh + data["bocni_hranol_vyska"] / 2.0,
                ),
                (max(1650.0, L * 0.28), celkova_vyska + max(25.0, celkova_vyska * 0.14)),
                f"Boční hranol {data['bocni_hranol_vyska']:.0f}×{data['bocni_hranol_sirka']:.0f} mm",
                fontsize=7.5,
            )

        if data["dolni_svlak"]:
            cil_x_svlak = first_yp + wh + max(140.0, L * 0.025)
            pridej_popis_prvku(
                ax_side,
                (cil_x_svlak, z_svlak + data["svlak_vyska"] * 0.5),
                (max(1650.0, L * 0.28), -max(70.0, celkova_vyska * 0.36)),
                f"Dolní svlak {data['svlak_vyska']:.0f}×{data['svlak_sirka']:.0f} mm",
                fontsize=7.5,
            )

        ax_side.set_xlim(-max(140.0, L * 0.03), L + max(260.0, L * 0.06))
        ax_side.set_ylim(-max(225.0, celkova_vyska * 1.15), celkova_vyska + max(195.0, celkova_vyska * 1.05))
        ax_side.set_aspect("equal", adjustable="box")
        ax_side.axis("off")

        fig2.tight_layout(rect=[0, 0, 1, 0.95])
        pdf.savefig(fig2)
        plt.close(fig2)

        fig3, (ax_front, ax_tbl) = plt.subplots(
            2, 1, figsize=(11.69, 8.27), gridspec_kw={"height_ratios": [1.1, 1.0]}
        )
        fig3.suptitle(nazev_palety, fontsize=title_fontsize, fontweight="bold")

        if data["dolni_svlak"]:
            for xs in data["x_svlaky"]:
                ax_front.add_patch(
                    Rectangle(
                        (xs, z_svlak),
                        data["svlak_sirka"],
                        data["svlak_vyska"],
                        facecolor="#B89E48",
                        edgecolor="#3B3212",
                        linewidth=0.85,
                    )
                )

        ax_front.add_patch(
            Rectangle((0, z_pric), W, hh, facecolor="#C9B058", edgecolor="#3B3212", linewidth=0.9)
        )
        for xp in data["x_podelne"]:
            ax_front.add_patch(
                Rectangle((xp, z_podel), wh, hh, facecolor="#E5D17E", edgecolor="#4A3F16", linewidth=0.9)
            )

        if data["bocni_hranoly"]:
            ax_front.add_patch(
                Rectangle(
                    (0, z_podel + hh),
                    W,
                    data["bocni_hranol_vyska"],
                    facecolor="#E8CE72",
                    edgecolor="#3B3212",
                    linewidth=0.9,
                )
            )
        else:
            ax_front.add_patch(
                Rectangle((0, z_prkna), W, tp, facecolor="#F7E9AC", edgecolor="#4A3F16", linewidth=0.8)
            )

        pridej_kotu_2d(
            ax_front,
            (0, celkova_vyska),
            (W, celkova_vyska),
            f"Šířka = {W:.0f} mm",
            offset=max(45.0, celkova_vyska * 0.25),
            horizontal=True,
            text_above=True,
        )

        for i, m in enumerate(data["svetle_mezery_podelne"]):
            x_start = data["x_podelne"][i] + wh
            x_end = data["x_podelne"][i + 1]
            pridej_kotu_2d(
                ax_front,
                (x_start, z_podel + hh * 0.5),
                (x_end, z_podel + hh * 0.5),
                f"mezera ~{m:.0f} mm",
                offset=-max(35.0, hh * 0.35),
                horizontal=True,
                fontsize=7.5,
                text_above=True,
            )

        pridej_popis_prvku(
            ax_front,
            (0.0, z_pric + hh * 0.5),
            (-max(220.0, W * 0.26), z_pric + hh * 0.5),
            f"Spodní hranol\n{hh:.0f}×{wh:.0f} mm",
            fontsize=7.5,
        )
        pridej_popis_prvku(
            ax_front,
            (data["x_podelne"][0] + wh / 2.0, z_podel + hh / 2.0),
            (-max(220.0, W * 0.26), z_podel + hh + max(35.0, hh * 0.38)),
            f"Podélný hranol\n{hh:.0f}×{wh:.0f} mm",
            fontsize=7.5,
        )
        if data["bocni_hranoly"]:
            pridej_popis_prvku(
                ax_front,
                (W * 0.85, z_podel + hh + data["bocni_hranol_vyska"] / 2.0),
                (W + max(230.0, W * 0.28), z_podel + hh + data["bocni_hranol_vyska"] / 2.0),
                f"Boční hranol\n{data['bocni_hranol_vyska']:.0f}×{data['bocni_hranol_sirka']:.0f} mm",
                fontsize=7.5,
            )
        else:
            pridej_popis_prvku(
                ax_front,
                (W * 0.85, z_prkna + tp / 2.0),
                (W + max(230.0, W * 0.28), z_prkna + tp / 2.0),
                f"Prkno\n{tp:.0f}×{wp:.0f} mm",
                fontsize=7.5,
            )

        if data["dolni_svlak"]:
            posledni_svlak_x = data["x_svlaky"][-1] + data["svlak_sirka"] / 2.0
            pridej_popis_prvku(
                ax_front,
                (posledni_svlak_x, z_svlak + data["svlak_vyska"] * 0.5),
                (W + max(230.0, W * 0.28), z_svlak + data["svlak_vyska"] * 0.5),
                f"Dolní svlak\n{data['svlak_vyska']:.0f}×{data['svlak_sirka']:.0f} mm",
                fontsize=7.5,
            )

        ax_front.set_xlim(-max(340.0, W * 0.40), W + max(360.0, W * 0.44))
        ax_front.set_ylim(-max(130.0, celkova_vyska * 0.85), celkova_vyska + max(105.0, celkova_vyska * 0.58))
        ax_front.set_aspect("equal", adjustable="box")
        ax_front.axis("off")

        ax_tbl.axis("off")
        radky_tabulky = [
            ["Rozměr palety (Š × D)", f"{W:.0f} × {L:.0f} mm"],
            ["Horní prkna (tl. × š.)", f"{tp:.0f} × {wp:.0f} mm"],
            ["Hranoly (výška × šířka)", f"{hh:.0f} × {wh:.0f} mm"],
            ["Zadaná / výsledná mezera prken", f"~{data['mezera_zadana']:.1f} mm  /  ~{g:.2f} mm"],
            ["Počet horních prken", f"{data['pocet_prken']} ks"],
            ["Počet spodních hranolů", f"{len(data['y_pricne'])} ks (odsazení: {data['odsazeni']:.0f} mm)"],
            ["Počet podélných hranolů", f"{data['pocet_podelnych']} ks (rozteče: {mezery_str})"],
            [
                "Dolní svlak",
                f"Ano — {data['pocet_svlaku']} ks ({data['svlak_vyska']:.0f}×{data['svlak_sirka']:.0f} mm, odsazení: {data['odsazeni']:.0f} mm)"
                if data["dolni_svlak"]
                else "Ne",
            ],
            [
                "Boční hranoly (2 ks na vršku)",
                f"Ano ({data['bocni_hranol_vyska']:.0f}×{data['bocni_hranol_sirka']:.0f} mm)"
                if data["bocni_hranoly"]
                else "Ne",
            ],
            ["IPPC", "Tepelně ošetřeno dle IPPC pro zámořský vývoz" if data["ippc"] else "Ne"],
            ["Celková konstrukční výška", f"{celkova_vyska:.0f} mm"],
        ]
        tab = ax_tbl.table(
            cellText=radky_tabulky,
            colLabels=["Parametr", "Hodnota"],
            loc="center",
            colWidths=[0.42, 0.52],
        )
        tab.auto_set_font_size(False)
        tab.set_fontsize(9.0)
        tab.scale(1, 1.25)

        fig3.tight_layout(rect=[0, 0, 1, 0.95])
        pdf.savefig(fig3)
        plt.close(fig3)

    return buf.getvalue()


def generuj_pdf(data: dict, vystupni_pdf: str):
    """Spojí 1. stranu (ReportLab 3D vektor) a strany 2–3 (2D výkresy a souhrn) do výsledného PDF."""
    pdf_s1 = generuj_stranu1_reportlab(data)
    pdf_s23 = generuj_strany23_matplotlib(data)

    writer = PdfWriter()
    for page in PdfReader(io.BytesIO(pdf_s1)).pages:
        writer.add_page(page)
    for page in PdfReader(io.BytesIO(pdf_s23)).pages:
        writer.add_page(page)

    with open(vystupni_pdf, "wb") as f:
        writer.write(f)


def ziskej_cestu_xml() -> str:
    """Vrátí cestu k souboru XML ve stejné složce jako tento skript."""
    slozka = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(slozka, XML_FILENAME)


def nacti_konfigurace_z_xml(xml_cesta: str) -> list[dict]:
    """Načte seznam uložených konfigurací z XML souboru."""
    if not os.path.exists(xml_cesta):
        return []

    tree = ET.parse(xml_cesta)
    root = tree.getroot()
    vysledky = []

    for elem in root.findall("paleta"):
        nazev = elem.attrib.get("nazev", "")
        hodnoty = {}
        for child in elem:
            hodnoty[child.tag] = child.text or ""
        vysledky.append({"nazev": nazev, "hodnoty": hodnoty})

    return vysledky


def uloz_konfiguraci_do_xml(xml_cesta: str, nazev: str, hodnoty_poradi: list[tuple[str, str]]):
    """Uloží konfiguraci do XML, pokud tam ještě není; při shodě vyhodí ValueError."""
    if os.path.exists(xml_cesta):
        tree = ET.parse(xml_cesta)
        root = tree.getroot()
    else:
        root = ET.Element("palety")
        tree = ET.ElementTree(root)

    nove_hodnoty_dict = {k: v for k, v in hodnoty_poradi}

    for elem in root.findall("paleta"):
        existujici_nazev = elem.attrib.get("nazev", "")
        existujici_hodnoty = {child.tag: (child.text or "") for child in elem}
        if existujici_nazev == nazev or existujici_hodnoty == nove_hodnoty_dict:
            raise ValueError(f"Konfigurace '{nazev}' už v souboru {XML_FILENAME} existuje.")

    paleta_elem = ET.SubElement(root, "paleta", attrib={"nazev": nazev})
    for klic, hodnota in hodnoty_poradi:
        child = ET.SubElement(paleta_elem, klic)
        child.text = hodnota

    raw_xml = ET.tostring(root, encoding="utf-8")
    pretty_xml = minidom.parseString(raw_xml).toprettyxml(indent="  ", encoding="utf-8")
    with open(xml_cesta, "wb") as f:
        f.write(pretty_xml)


class PaletaGUI:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Generátor PDF výkresu palety")
        self.root.resizable(False, False)
        vycentruj_okno(self.root, 1140, 740)

        main_frame = ttk.Frame(root, padding=12)
        main_frame.pack(fill=tk.BOTH, expand=True)

        left_frame = ttk.Frame(main_frame)
        left_frame.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 14))

        right_frame = ttk.LabelFrame(main_frame, text="3D náhled palety", padding=8)
        right_frame.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

        ttk.Label(left_frame, text="Parametry palety (v mm)", font=("Segoe UI", 12, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8)
        )

        self.vars = {
            "sirka": tk.StringVar(value="1000"),
            "delka": tk.StringVar(value="6000"),
            "prkno_tloustka": tk.StringVar(value="22"),
            "prkno_sirka": tk.StringVar(value="95"),
            "hranol_vyska": tk.StringVar(value="95"),
            "hranol_sirka": tk.StringVar(value="95"),
            "mezera_zadana": tk.StringVar(value="40"),
            "pocet_spodnich": tk.StringVar(value="4"),
            "pocet_podelnych": tk.StringVar(value="3"),
            "pocet_svlaku": tk.StringVar(value="3"),
            "svlak_vyska": tk.StringVar(value="22"),
            "svlak_sirka": tk.StringVar(value="95"),
            "bocni_hranol_vyska": tk.StringVar(value="95"),
            "bocni_hranol_sirka": tk.StringVar(value="95"),
        }

        self.bool_vars = {
            "ippc": tk.BooleanVar(value=False),
            "dolni_svlak": tk.BooleanVar(value=False),
            "bocni_hranoly": tk.BooleanVar(value=False),
            "odsadit_okraje": tk.BooleanVar(value=False),
        }

        r = 1
        cisla_polozky = [
            ("Šířka palety [mm] (výchozí 1000):", "sirka"),
            ("Délka palety [mm] (výchozí 6000):", "delka"),
            ("Tloušťka prkna [mm] (výchozí 22):", "prkno_tloustka"),
            ("Šířka prkna [mm] (výchozí 95):", "prkno_sirka"),
            ("Výška hranolu [mm] (výchozí 95):", "hranol_vyska"),
            ("Šířka hranolu [mm] (výchozí 95):", "hranol_sirka"),
            ("Přibližná mezera mezi prkny [mm] (výchozí 40):", "mezera_zadana"),
            ("Počet spodních hranolů (výchozí 4):", "pocet_spodnich"),
            ("Počet podélných hranolů (výchozí 3):", "pocet_podelnych"),
        ]

        for popisek, key in cisla_polozky:
            ttk.Label(left_frame, text=popisek).grid(row=r, column=0, sticky="w", pady=3, padx=(0, 8))
            ttk.Entry(left_frame, textvariable=self.vars[key], width=14).grid(row=r, column=1, sticky="e", pady=3)
            r += 1

        ttk.Checkbutton(left_frame, text="IPPC", variable=self.bool_vars["ippc"]).grid(
            row=r, column=0, columnspan=2, sticky="w", pady=(5, 2)
        )
        r += 1

        ttk.Checkbutton(left_frame, text="Dolní svlak", variable=self.bool_vars["dolni_svlak"]).grid(
            row=r, column=0, columnspan=2, sticky="w", pady=(5, 2)
        )
        r += 1
        for popisek, key in [
            ("Počet svlaků (výchozí 3):", "pocet_svlaku"),
            ("Výška svlaku [mm] (výchozí 22):", "svlak_vyska"),
            ("Šířka svlaku [mm] (výchozí 95):", "svlak_sirka"),
        ]:
            ttk.Label(left_frame, text="    " + popisek).grid(row=r, column=0, sticky="w", pady=2, padx=(0, 8))
            ttk.Entry(left_frame, textvariable=self.vars[key], width=14).grid(row=r, column=1, sticky="e", pady=2)
            r += 1

        ttk.Checkbutton(left_frame, text="Boční hranoly", variable=self.bool_vars["bocni_hranoly"]).grid(
            row=r, column=0, columnspan=2, sticky="w", pady=(5, 2)
        )
        r += 1
        for popisek, key in [
            ("Výška bočního hranolu [mm] (výchozí 95):", "bocni_hranol_vyska"),
            ("Šířka bočního hranolu [mm] (výchozí 95):", "bocni_hranol_sirka"),
        ]:
            ttk.Label(left_frame, text="    " + popisek).grid(row=r, column=0, sticky="w", pady=2, padx=(0, 8))
            ttk.Entry(left_frame, textvariable=self.vars[key], width=14).grid(row=r, column=1, sticky="e", pady=2)
            r += 1

        ttk.Checkbutton(left_frame, text="Odsadit okraje palety", variable=self.bool_vars["odsadit_okraje"]).grid(
            row=r, column=0, columnspan=2, sticky="w", pady=(5, 8)
        )
        r += 1

        btn_frame1 = ttk.Frame(left_frame)
        btn_frame1.grid(row=r, column=0, columnspan=2, sticky="ew", pady=(6, 5))
        ttk.Button(btn_frame1, text="Spočítat náhled", command=self.spocitat_nahled).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(btn_frame1, text="Generovat PDF", command=self.ulozit_pdf).pack(side=tk.RIGHT)
        r += 1

        btn_frame2 = ttk.Frame(left_frame)
        btn_frame2.grid(row=r, column=0, columnspan=2, sticky="ew", pady=(2, 5))
        ttk.Button(btn_frame2, text="Uložit do XML", command=self.ulozit_do_xml).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(btn_frame2, text="Načíst z XML", command=self.otevrit_okno_nacist_xml).pack(side=tk.RIGHT)
        r += 1

        btn_frame3 = ttk.Frame(left_frame)
        btn_frame3.grid(row=r, column=0, columnspan=2, sticky="ew", pady=(2, 0))
        ttk.Button(btn_frame3, text="Exportovat do STP", command=self.ulozit_stp).pack(side=tk.LEFT)

        self.canvas = tk.Canvas(
            right_frame, width=620, height=660, bg="#FFFFFF", highlightthickness=1, highlightbackground="#CBD5E1"
        )
        self.canvas.pack(fill=tk.BOTH, expand=True)

    def _nacti_a_spocitej(self):
        try:
            sirka = float(self.vars["sirka"].get().replace(",", "."))
            delka = float(self.vars["delka"].get().replace(",", "."))
            prkno_tloustka = float(self.vars["prkno_tloustka"].get().replace(",", "."))
            prkno_sirka = float(self.vars["prkno_sirka"].get().replace(",", "."))
            hranol_vyska = float(self.vars["hranol_vyska"].get().replace(",", "."))
            hranol_sirka = float(self.vars["hranol_sirka"].get().replace(",", "."))
            mezera_zadana = float(self.vars["mezera_zadana"].get().replace(",", "."))
            pocet_spodnich = int(float(self.vars["pocet_spodnich"].get().replace(",", ".")))
            pocet_podelnych = int(float(self.vars["pocet_podelnych"].get().replace(",", ".")))
            pocet_svlaku = int(float(self.vars["pocet_svlaku"].get().replace(",", ".")))
            svlak_vyska = float(self.vars["svlak_vyska"].get().replace(",", "."))
            svlak_sirka = float(self.vars["svlak_sirka"].get().replace(",", "."))
            bocni_hranol_vyska = float(self.vars["bocni_hranol_vyska"].get().replace(",", "."))
            bocni_hranol_sirka = float(self.vars["bocni_hranol_sirka"].get().replace(",", "."))
        except ValueError:
            raise ValueError("Všechny zadané číselné hodnoty musí být platná čísla.")

        return vypocitej_paletu(
            sirka=sirka,
            delka=delka,
            prkno_tloustka=prkno_tloustka,
            prkno_sirka=prkno_sirka,
            hranol_vyska=hranol_vyska,
            hranol_sirka=hranol_sirka,
            mezera_zadana=mezera_zadana,
            pocet_spodnich=pocet_spodnich,
            pocet_podelnych=pocet_podelnych,
            ippc=self.bool_vars["ippc"].get(),
            dolni_svlak=self.bool_vars["dolni_svlak"].get(),
            pocet_svlaku=pocet_svlaku,
            svlak_vyska=svlak_vyska,
            svlak_sirka=svlak_sirka,
            bocni_hranoly=self.bool_vars["bocni_hranoly"].get(),
            bocni_hranol_vyska=bocni_hranol_vyska,
            bocni_hranol_sirka=bocni_hranol_sirka,
            odsadit_okraje=self.bool_vars["odsadit_okraje"].get(),
        )

    def _vykresli_3d_nahled(self, data: dict):
        """Vykreslí 3D izometrický náhled palety přímo na tk.Canvas vpravo."""
        self.canvas.delete("all")
        self.canvas.update_idletasks()
        cw = max(200, self.canvas.winfo_width())
        ch = max(200, self.canvas.winfo_height())

        W = data["sirka"]
        L = data["delka"]
        tp = data["prkno_tloustka"]
        hh = data["hranol_vyska"]

        z_pric = data["svlak_vyska"] if data["dolni_svlak"] else 0.0
        z_podel = z_pric + hh
        z_prkna = z_podel + hh

        max_top_z = z_prkna + tp
        if data["bocni_hranoly"]:
            max_top_z = max(max_top_z, z_podel + hh + data["bocni_hranol_vyska"])

        rohy_3d = [
            (0, 0, 0),
            (W, 0, 0),
            (W, L, 0),
            (0, L, 0),
            (0, 0, max_top_z),
            (W, 0, max_top_z),
            (W, L, max_top_z),
            (0, L, max_top_z),
        ]
        iso_pts = [_iso_pt(x, y, z) for x, y, z in rohy_3d]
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

        stred_u = (min_u + max_u) / 2.0
        stred_v = (min_v + max_v) / 2.0
        cil_x = cw / 2.0
        cil_y = ch / 2.0 + 10.0

        def tr(u, v):
            return cil_x + (u - stred_u) * scale, cil_y - (v - stred_v) * scale

        self.canvas.create_text(
            cw / 2.0,
            24,
            text=_sestav_hlavicku_pdf(data),
            font=("Segoe UI", 10 if data["ippc"] else 11, "bold"),
            fill="#111111",
        )

        def kresli_poly(body, fill_col, width=1.0):
            coords = [coord for pt in body for coord in pt]
            self.canvas.create_polygon(coords, fill=fill_col, outline="#3D3412", width=width)

        for x0, y0, z0, dx, dy, dz, c_top, c_fx, c_ry, _ in _ziskej_3d_kvadry(data):
            p000 = tr(*_iso_pt(x0, y0, z0))
            p100 = tr(*_iso_pt(x0 + dx, y0, z0))
            p110 = tr(*_iso_pt(x0 + dx, y0 + dy, z0))
            p001 = tr(*_iso_pt(x0, y0, z0 + dz))
            p101 = tr(*_iso_pt(x0 + dx, y0, z0 + dz))
            p111 = tr(*_iso_pt(x0 + dx, y0 + dy, z0 + dz))
            p011 = tr(*_iso_pt(x0, y0 + dy, z0 + dz))

            kresli_poly([p000, p100, p101, p001], c_fx)
            kresli_poly([p100, p110, p111, p101], c_ry)
            kresli_poly([p001, p101, p111, p011], c_top)

    def _sestav_hodnoty_pro_xml(self) -> list[tuple[str, str]]:
        poradi = []
        for key, var in self.vars.items():
            poradi.append((key, var.get().strip().replace(",", ".")))
        for key, bvar in self.bool_vars.items():
            poradi.append((key, "1" if bvar.get() else "0"))
        return poradi

    def spocitat_nahled(self):
        try:
            d = self._nacti_a_spocitej()
            self._vykresli_3d_nahled(d)
        except ValueError as e:
            messagebox.showerror("Chyba vstupu", str(e))

    def ulozit_pdf(self):
        try:
            d = self._nacti_a_spocitej()
        except ValueError as e:
            messagebox.showerror("Chyba vstupu", str(e))
            return

        cesta = filedialog.asksaveasfilename(
            title="Uložit výkres palety jako PDF",
            defaultextension=".pdf",
            initialfile=f"paleta_{int(d['sirka'])}x{int(d['delka'])}mm.pdf",
            filetypes=[("PDF soubory", "*.pdf")],
        )
        if not cesta:
            return

        try:
            generuj_pdf(d, cesta)
            messagebox.showinfo("Hotovo", f"PDF výkres byl úspěšně vygenerován:\n{os.path.abspath(cesta)}")
        except Exception as e:
            messagebox.showerror("Chyba při generování PDF", str(e))

    def ulozit_stp(self):
        try:
            d = self._nacti_a_spocitej()
        except ValueError as e:
            messagebox.showerror("Chyba vstupu", str(e))
            return

        if not HAS_CADQUERY:
            messagebox.showerror(
                "Chybí CadQuery",
                "Pro export do formátu .stp je potřeba nainstalovat knihovnu cadquery:\n\npip install cadquery",
            )
            return

        cesta = filedialog.asksaveasfilename(
            title="Exportovat 3D model palety jako STP",
            defaultextension=".stp",
            initialfile=f"paleta_{int(d['sirka'])}x{int(d['delka'])}mm.stp",
            filetypes=[("STEP soubory", "*.stp *.step")],
        )
        if not cesta:
            return

        try:
            exportuj_do_stp(d, cesta)
            messagebox.showinfo("Hotovo", f"3D sestava (.stp) byla úspěšně exportována:\n{os.path.abspath(cesta)}")
        except Exception as e:
            messagebox.showerror("Chyba při exportu STP", str(e))

    def ulozit_do_xml(self):
        try:
            d = self._nacti_a_spocitej()
            vlastni_nazev = simpledialog.askstring(
                "Název konfigurace",
                "Zadejte název palety (bude doplněn o -šířkaxdélka):",
                parent=self.root,
            )
            if vlastni_nazev is None:
                return
            vlastni_nazev = vlastni_nazev.strip()
            if not vlastni_nazev:
                raise ValueError("Název konfigurace nesmí být prázdný.")

            nazev = f"{vlastni_nazev}-{int(d['sirka'])}x{int(d['delka'])}"
            hodnoty_poradi = self._sestav_hodnoty_pro_xml()
            xml_cesta = ziskej_cestu_xml()
            uloz_konfiguraci_do_xml(xml_cesta, nazev, hodnoty_poradi)
            messagebox.showinfo("Uloženo do XML", f"Konfigurace '{nazev}' byla uložena do:\n{xml_cesta}")
        except ValueError as e:
            messagebox.showerror("Chyba ukládání do XML", str(e))
        except Exception as e:
            messagebox.showerror("Chyba XML", f"Nepodařilo se uložit do XML:\n{e}")

    def otevrit_okno_nacist_xml(self):
        xml_cesta = ziskej_cestu_xml()
        try:
            polozky_xml = nacti_konfigurace_z_xml(xml_cesta)
        except Exception as e:
            messagebox.showerror("Chyba čtení XML", f"Nepodařilo se načíst {XML_FILENAME}:\n{e}")
            return

        if not polozky_xml:
            messagebox.showinfo("Prázdné XML", f"V souboru {XML_FILENAME} zatím nejsou uloženy žádné palety.")
            return

        win = tk.Toplevel(self.root)
        win.title("Načíst konfiguraci z XML")
        win.resizable(False, False)
        vycentruj_okno(win, 440, 320)
        win.transient(self.root)
        win.grab_set()

        ttk.Label(win, text="Vyberte uloženou paletu (kliknutím načtete):", font=("Segoe UI", 10, "bold")).pack(
            anchor="w", padx=12, pady=(12, 6)
        )

        list_frame = ttk.Frame(win)
        list_frame.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 10))

        scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL)
        listbox = tk.Listbox(list_frame, yscrollcommand=scrollbar.set, font=("Segoe UI", 10), selectmode=tk.SINGLE)
        scrollbar.config(command=listbox.yview)

        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        for item in polozky_xml:
            listbox.insert(tk.END, item["nazev"])

        def aplikuj_vyber(event=None):
            sel = listbox.curselection()
            if not sel:
                return
            vybrana = polozky_xml[sel[0]]
            for key, var in self.vars.items():
                if key in vybrana["hodnoty"]:
                    var.set(vybrana["hodnoty"][key])
            for key, bvar in self.bool_vars.items():
                if key in vybrana["hodnoty"]:
                    bvar.set(vybrana["hodnoty"][key] in ("1", "True", "true"))
            win.destroy()

        listbox.bind("<ButtonRelease-1>", aplikuj_vyber)
        listbox.bind("<Return>", aplikuj_vyber)

        ttk.Button(win, text="Zavřít", command=win.destroy).pack(pady=(0, 10))


if __name__ == "__main__":
    root = tk.Tk()
    app = PaletaGUI(root)
    root.mainloop()