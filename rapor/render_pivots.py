"""Pivot destek/direnç tabloları (HTML e-posta + düz metin)."""
from __future__ import annotations

from datetime import date
from html import escape as esc

from .pivots import INSTRUMENTS, LEVELS, PERIODS
from .render import AYLAR

RES_C, SUP_C, PIV_C, HL_BG = "#B91C1C", "#15803D", "#111827", "#FEF3C7"
LEVEL_NAMES = {"R3": "Direnç 3", "R2": "Direnç 2", "R1": "Direnç 1", "P": "Pivot",
               "S1": "Destek 1", "S2": "Destek 2", "S3": "Destek 3"}


def _num(x, d=2):
    s = f"{x:,.{d}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def fmt(x, unit):
    if x is None:
        return "—"
    d = 0 if x >= 10000 else 2
    return f"${_num(x, d)}" if unit == "$" else f"{_num(x, d)} ₺"


def basis_label(pk, per) -> str:
    """Hangi dönemin verisinden hesaplandığı: 23.11 / 16–20.11 / Ekim."""
    if not per:
        return ""
    a, b = date.fromisoformat(per["basis"]["from"]), date.fromisoformat(per["basis"]["to"])
    if pk == "g":
        return f"{b:%d.%m}"
    if pk == "h":
        return f"{a:%d}–{b:%d.%m}" if a.month == b.month else f"{a:%d.%m}–{b:%d.%m}"
    return AYLAR[a.month - 1]


def level_color(lv):
    return RES_C if lv.startswith("R") else SUP_C if lv.startswith("S") else PIV_C


def source_note(pv: dict) -> str:
    names = sorted(set(pv.get("sources", {}).values()))
    parts = []
    if names:
        parts.append("Veri: " + ", ".join(names))
    if pv.get("from_cache"):
        parts.append("bazı semboller için kayıtlı veri kullanıldı")
        if not pv.get("has_key", True):
            parts.append("güncel veri için TWELVEDATA_API_KEY ayarını ekleyin (README)")
    return "; ".join(parts)


def html_pivots(pv: dict | None) -> str:
    if not pv:
        return ""
    th = ("padding:6px 4px;border-bottom:2px solid #E5E7EB;font-size:11px;color:#6B7280;"
          "font-weight:600;text-align:right;white-space:nowrap;")
    td = "padding:5px 4px;border-bottom:1px solid #F1F1F1;font-size:12px;text-align:right;white-space:nowrap;"
    p = ['<tr><td class="pad" style="padding:18px 24px 0;">'
         '<div style="font-size:16px;font-weight:700;">📐 Pivot destek / direnç seviyeleri</div>'
         '<div style="font-size:11px;color:#78716C;margin:2px 0 4px;line-height:1.5;">'
         'Klasik pivot; önceki günün, haftanın ve ayın en yüksek, en düşük ve kapanış '
         'fiyatlarından hesaplanır. <span style="color:#B91C1C;">R = direnç</span>, '
         '<span style="color:#15803D;">S = destek</span>, P = pivot. '
         '<span style="background:#FEF3C7;">Sarı</span> hücreler fiyatın arasında bulunduğu '
         'en yakın destek ve direnci gösterir.</div>']
    any_table = False
    for key, name, unit, _, _ in INSTRUMENTS:
        r = pv["table"].get(key)
        if not r or not any(r["periods"].values()):
            continue
        any_table = True
        price = f' – fiyat {esc(fmt(r["price"], unit))}' if r["price"] else ""
        p.append(f'<div style="font-size:13px;font-weight:700;margin:12px 0 2px;">'
                 f'{esc(name)}<span style="font-weight:400;color:#57534E;">{price}</span></div>')
        p.append('<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
                 'style="border-collapse:collapse;"><tr>'
                 f'<th style="{th}text-align:left;">Seviye</th>')
        for pk, pname in PERIODS:
            per = r["periods"][pk]
            lab = basis_label(pk, per)
            p.append(f'<th style="{th}">{esc(pname)}'
                     + (f'<br><span style="font-weight:400;font-size:10px;">{esc(lab)}</span>' if lab else "")
                     + '</th>')
        p.append('</tr>')
        for lv in LEVELS:
            col = level_color(lv)
            fw = "font-weight:700;" if lv == "P" else ""
            p.append(f'<tr><td style="{td}text-align:left;color:{col};{fw}">{lv}</td>')
            for pk, _ in PERIODS:
                per = r["periods"][pk]
                if not per:
                    p.append(f'<td style="{td}color:#A8A29E;">—</td>')
                    continue
                pos = per["position"] or {}
                hl = f"background:{HL_BG};" if lv in (pos.get("support"), pos.get("resistance")) else ""
                p.append(f'<td style="{td}{hl}{fw}color:{col};">'
                         f'{esc(fmt(per["levels"][lv], unit))}</td>')
            p.append('</tr>')
        p.append(f'<tr><td style="{td}text-align:left;color:#57534E;font-size:11px;">Konum</td>')
        for pk, _ in PERIODS:
            per = r["periods"][pk]
            txt = per["position"]["text"] if per and per["position"] else "—"
            p.append(f'<td style="{td}font-size:11px;color:#57534E;">{esc(txt)}</td>')
        p.append('</tr></table>')
    if not any_table:
        p.append('<div style="font-size:12px;color:#78716C;">Pivot hesabı için gereken '
                 'yüksek/düşük fiyat verisi bugün alınamadı.</div>')
    note = source_note(pv)
    p.append('<div style="font-size:11px;color:#78716C;margin-top:6px;line-height:1.5;">'
             'Gram TL seviyeleri ons fiyatı × o günün USD/TL kapanışı ÷ 31,1035 ile türetilir. '
             'Bir dönemin verisi eksikse o sütun "—" gösterilir.'
             + (f' {esc(note)}.' if note else "") + '</div></td></tr>')
    return "".join(p)


def text_pivots(pv: dict | None) -> str:
    if not pv:
        return ""
    L = ["PİVOT DESTEK / DİRENÇ (Klasik) – Günlük / Haftalık / Aylık"]
    for key, name, unit, _, _ in INSTRUMENTS:
        r = pv["table"].get(key)
        if not r or not any(r["periods"].values()):
            continue
        L.append(f"{name} (fiyat {fmt(r['price'], unit)})")
        for lv in LEVELS:
            cells = []
            for pk, _ in PERIODS:
                per = r["periods"][pk]
                cells.append(fmt(per["levels"][lv], unit) if per else "—")
            L.append(f"  {lv:<3} " + " / ".join(f"{c:>12}" for c in cells))
        pos = [(r["periods"][pk]["position"] or {}).get("text", "—") if r["periods"][pk] else "—"
               for pk, _ in PERIODS]
        L.append("  Konum: " + " / ".join(pos))
    return "\n".join(L)
