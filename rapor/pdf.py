"""Raporun A4 PDF hâli (e-postaya ek olarak gönderilir).

reportlab ile üretilir (sistem kütüphanesi gerektirmez). Türkçe karakterler ve ₺
işareti için matplotlib ile gelen DejaVu Sans yazı tipi kullanılır.
"""
from __future__ import annotations

import io
import logging
import os
from datetime import datetime
from xml.sax.saxutils import escape

from . import render as R
from . import render_signals as RS
from .history import METRICS
from . import render_pivots as RP
from .pivots import INSTRUMENTS as PV_INSTRUMENTS
from .pivots import LEVELS as PV_LEVELS
from .pivots import PERIODS as PV_PERIODS
from .signals import HORIZONS, SERIES

log = logging.getLogger(__name__)

INK, MUTED, LINE = "#1C1917", "#78716C", "#E7E5E4"
UP, DOWN, FLAT = "#15803D", "#B91C1C", "#6B7280"


def _fonts():
    """DejaVu Sans'ı kaydeder; (normal, kalın) yazı tipi adlarını döner."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    if "DejaVu" in pdfmetrics.getRegisteredFontNames():
        return "DejaVu", "DejaVu-Bold"
    candidates = []
    try:
        import matplotlib
        candidates.append(os.path.join(matplotlib.get_data_path(), "fonts", "ttf"))
    except Exception:
        pass
    candidates += ["/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/dejavu"]
    for d in candidates:
        reg, bold = os.path.join(d, "DejaVuSans.ttf"), os.path.join(d, "DejaVuSans-Bold.ttf")
        if os.path.exists(reg) and os.path.exists(bold):
            pdfmetrics.registerFont(TTFont("DejaVu", reg))
            pdfmetrics.registerFont(TTFont("DejaVu-Bold", bold))
            from reportlab.lib.fonts import addMapping
            addMapping("DejaVu", 0, 0, "DejaVu")
            addMapping("DejaVu", 1, 0, "DejaVu-Bold")
            addMapping("DejaVu", 0, 1, "DejaVu")
            addMapping("DejaVu", 1, 1, "DejaVu-Bold")
            return "DejaVu", "DejaVu-Bold"
    raise RuntimeError("Türkçe karakter destekli yazı tipi (DejaVu Sans) bulunamadı")


def _e(s) -> str:
    return escape(str(s))


def _colored(txt, val) -> str:
    return f'<font color="{R.color(val)}">{_e(txt)}</font>'


def render_pdf(*, m: dict, now: datetime, snap, notes: list[str], alert_lines: list[str],
               holdings: list[dict], analysis: dict | None, chart_png: bytes | None,
               pivots: dict | None = None) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (Image, KeepTogether, Paragraph, SimpleDocTemplate,
                                    Spacer, Table, TableStyle)

    FN, FB = _fonts()
    C = colors.HexColor
    st = {
        "body": ParagraphStyle("body", fontName=FN, fontSize=8.6, leading=11.5, textColor=C(INK)),
        "small": ParagraphStyle("small", fontName=FN, fontSize=7.4, leading=9.6, textColor=C(MUTED)),
        "h1": ParagraphStyle("h1", fontName=FB, fontSize=16, leading=20, textColor=C("#FBBF24")),
        "sub": ParagraphStyle("sub", fontName=FN, fontSize=9, leading=12, textColor=C("#D6D3D1")),
        "h2": ParagraphStyle("h2", fontName=FB, fontSize=12, leading=15, textColor=C(INK),
                             spaceBefore=9, spaceAfter=4),
        "h3": ParagraphStyle("h3", fontName=FB, fontSize=9.5, leading=12, textColor=C(INK)),
        "cell": ParagraphStyle("cell", fontName=FN, fontSize=8, leading=10, textColor=C(INK)),
        "cellr": ParagraphStyle("cellr", fontName=FN, fontSize=8, leading=10, textColor=C(INK),
                                alignment=TA_RIGHT),
        "cellb": ParagraphStyle("cellb", fontName=FB, fontSize=8, leading=10, textColor=C(INK)),
    }
    P = lambda t, s="body": Paragraph(t, st[s])  # noqa: E731
    W = A4[0] - 30 * mm
    story = []

    def grid_table(data, widths, header=True, align_right_from=1, extra=()):
        t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
        style = [
            ("FONTNAME", (0, 0), (-1, -1), FN), ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LINEBELOW", (0, 0), (-1, -1), 0.4, C("#F1F1F1")),
            ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
            ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("ALIGN", (align_right_from, 0), (-1, -1), "RIGHT"),
        ]
        if header:
            style += [("FONTNAME", (0, 0), (-1, 0), FB), ("FONTSIZE", (0, 0), (-1, 0), 7.4),
                      ("TEXTCOLOR", (0, 0), (-1, 0), C(MUTED)),
                      ("LINEBELOW", (0, 0), (-1, 0), 1, C("#D6D3D1"))]
        t.setStyle(TableStyle(style + list(extra)))
        return t

    # --- başlık
    head = Table([[P("Altın &amp; Gümüş Günlük Rapor", "h1")],
                  [P("Fiyatlar · Al-sat sinyalleri · Strateji", "sub")],
                  [P(f"{_e(R.tr_date(now))} · {now:%H:%M} (TSİ)", "sub")]], colWidths=[W])
    head.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), C("#1C1917")),
                              ("LEFTPADDING", (0, 0), (-1, -1), 10),
                              ("TOPPADDING", (0, 0), (0, 0), 9),
                              ("BOTTOMPADDING", (0, -1), (-1, -1), 9)]))
    story += [head, Spacer(1, 6)]

    def box(lines, bg, border):
        t = Table([[P("<br/>".join(lines))]], colWidths=[W])
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), C(bg)),
                               ("BOX", (0, 0), (-1, -1), 0.6, C(border)),
                               ("LEFTPADDING", (0, 0), (-1, -1), 7),
                               ("TOPPADDING", (0, 0), (-1, -1), 5),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
        return t

    if alert_lines:
        story += [box(["<b>Dikkat: sert hareket</b>"] + [f"• {_e(x)}" for x in alert_lines],
                      "#FEF3C7", "#F59E0B"), Spacer(1, 4)]
    if notes:
        story += [box([f"• {_e(n)}" for n in notes], "#F3F4F6", "#E5E7EB"), Spacer(1, 4)]

    # --- özet kartlar
    cards = []
    for key in ("gram_gold_try", "gram_silver_try", "xau_usd", "xag_usd"):
        label, unit, d, _ = METRICS[key]
        v = m[key]
        c = v["changes"]["1g"]
        cards.append([P(f'<font size="7.5" color="{MUTED}">{_e(label)}</font>'),
                      P(f'<font name="{FB}" size="13">{_e(R.money(v["value"], unit, d))}</font>'),
                      P(_colored(R.pct(c), c) + f' <font color="{MUTED}" size="7">günlük</font>')])
    ct = Table([[c[0] for c in cards], [c[1] for c in cards], [c[2] for c in cards]],
               colWidths=[W / 4] * 4)
    ct.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, -1), C("#FEF9C3")),
                            ("BACKGROUND", (2, 0), (2, -1), C("#FEF9C3")),
                            ("BACKGROUND", (1, 0), (1, -1), C("#F3F4F6")),
                            ("BACKGROUND", (3, 0), (3, -1), C("#F3F4F6")),
                            ("LINEAFTER", (0, 0), (2, -1), 3, colors.white),
                            ("TOPPADDING", (0, 0), (-1, -1), 2),
                            ("LEFTPADDING", (0, 0), (-1, -1), 7)]))
    story += [Spacer(1, 2), ct]

    # --- sinyaller
    an = analysis
    if an:
        story.append(P("Al-Sat Sinyalleri", "h2"))
        story.append(P("Günlük: 1-5 gün · Haftalık: 1-4 hafta · Aylık: 1-3 ay vade. "
                       "Skor -100 (güçlü sat) … +100 (güçlü al).", "small"))
        data = [["", *[HORIZONS[h][0] for h in HORIZONS]]]
        extra = []
        for r, (key, metal, base, _) in enumerate(SERIES, start=1):
            e = an["series"].get(key)
            row = [P(f"<b>{_e(metal)}</b> <font color='{MUTED}' size='7'>{_e(base)}</font>", "cell")]
            for cidx, hz in enumerate(HORIZONS, start=1):
                s = e and e["signals"].get(hz)
                if s:
                    fg, bg = RS.TONES[s.tone]
                    row.append(P(f'<font color="{fg}"><b>{_e(s.short)}</b> ({s.score:+.0f})</font>',
                                 "cell"))
                    extra.append(("BACKGROUND", (cidx, r), (cidx, r), C(bg)))
                else:
                    row.append(P(f'<font color="{MUTED}">Yetersiz veri</font>', "cell"))
            data.append(row)
        extra += [("ALIGN", (1, 0), (-1, -1), "CENTER"),
                  ("LINEAFTER", (1, 1), (-2, -1), 2, colors.white)]
        story.append(Spacer(1, 3))
        story.append(grid_table(data, [W * 0.31] + [W * 0.23] * 3, extra=extra))
        if an["changes"]:
            story += [Spacer(1, 4), box(["<b>Sinyal değişiklikleri:</b>"]
                                        + [f"• {_e(c)}" for c in an["changes"]],
                                        "#EFF6FF", "#BFDBFE")]

        # --- strateji
        for key, other in (("gram_gold_try", "xau_usd"), ("gram_silver_try", "xag_usd")):
            e = an["series"].get(key)
            if not e:
                continue
            story.append(P(f"{_e(e['metal'])} – Strateji önerisi "
                           f"<font size='8' color='{MUTED}'>(gram TL: "
                           f"{_e(R.money(e['price'], '₺'))})</font>", "h2"))
            for hz in HORIZONS:
                sig, plan = e["signals"].get(hz), e["plans"].get(hz)
                left = [P(f"<b>{HORIZONS[hz][0]}</b>", "h3")]
                if sig:
                    fg, bg = RS.TONES[sig.tone]
                    lab = Table([[P(f'<font color="{fg}"><b>{_e(sig.short)}</b></font>', "cell")]])
                    lab.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), C(bg)),
                                             ("LEFTPADDING", (0, 0), (-1, -1), 4),
                                             ("TOPPADDING", (0, 0), (-1, -1), 2),
                                             ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
                    left += [lab, P(f"skor {sig.score:+.0f}", "small")]
                    right = [P(_e(plan["action"])),
                             P(f"<b>Seviyeler:</b> {_e(RS._levels(plan, '₺'))}", "cell")]
                    for f in RS._top_factors(sig):
                        mark = "▲" if f.score > 0 else "▼" if f.score < 0 else "■"
                        right.append(P(_colored(mark, f.score) + f" {_e(f.text)}", "cell"))
                    conf = RS.confidence(e["rel"].get(hz))
                    if conf:
                        right.append(P(_e(conf), "small"))
                    caution = RS._caution(e, hz)
                    if caution:
                        right.append(P(f'<font color="#92400E">{_e(caution)}</font>', "cell"))
                else:
                    right = [P("Bu vade için henüz yeterli geçmiş veri yok.", "small")]
                t = Table([[left, right]], colWidths=[W * 0.17, W * 0.83])
                t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                       ("BOX", (0, 0), (-1, -1), 0.5, C(LINE)),
                                       ("LEFTPADDING", (0, 0), (-1, -1), 6),
                                       ("TOPPADDING", (0, 0), (-1, -1), 5),
                                       ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
                story += [KeepTogether(t), Spacer(1, 4)]
            o = an["series"].get(other)
            extra_lines = []
            if o:
                extra_lines.append("Küresel (ons $) görünüm: " + " · ".join(
                    f"{HORIZONS[h][0]}: {o['signals'][h].short if o['signals'].get(h) else '—'}"
                    for h in HORIZONS))
            if e.get("vol"):
                extra_lines.append(f"Yıllık oynaklık %{R.num(e['vol']['annual'], 0)}. "
                                   f"{e['vol']['text']}")
            for x in extra_lines:
                story.append(P(_e(x), "small"))

        gen = []
        if an.get("ratio"):
            r = an["ratio"]
            gen.append(f"<b>Altın/Gümüş rasyosu {R.num(r['ratio'], 1)}</b> (1 yıllık ort. "
                       f"{R.num(r['mean'], 1)}). {_e(r['text'])}")
        if an.get("fx"):
            gen.append(f"<b>Kur etkisi:</b> {_e(an['fx']['text'])}")
        if gen:
            story += [P("Dağılım ve genel değerlendirme", "h2"), box(gen, "#FAFAF9", LINE)]

    # --- pivot destek / direnç
    if pivots:
        def pivot_table(key, name, unit, width):
            r = pivots["table"].get(key)
            if not r or not any(r["periods"].values()):
                return None
            price = f" – fiyat {RP.fmt(r['price'], unit)}" if r["price"] else ""
            head = [P(f"<b>{_e(name)}</b><font color='{MUTED}' size='7.5'>{_e(price)}</font>", "cell")]
            data = [["Seviye"] + [P(f"<b>{pn}</b><br/><font size='6.5'>"
                                    f"{_e(RP.basis_label(pk, r['periods'][pk]))}</font>", "cellr")
                                  for pk, pn in PV_PERIODS]]
            extra = []
            for ri, lv in enumerate(PV_LEVELS, start=1):
                col = RP.level_color(lv)
                row = [P(f'<font color="{col}"><b>{lv}</b></font>', "cell")]
                for ci, (pk, _) in enumerate(PV_PERIODS, start=1):
                    per = r["periods"][pk]
                    if not per:
                        row.append(P(f'<font color="{MUTED}">—</font>', "cellr"))
                        continue
                    b1, b2 = ("<b>", "</b>") if lv == "P" else ("", "")
                    row.append(P(f'<font color="{col}">{b1}{_e(RP.fmt(per["levels"][lv], unit))}{b2}</font>',
                                 "cellr"))
                    pos = per["position"] or {}
                    if lv in (pos.get("support"), pos.get("resistance")):
                        extra.append(("BACKGROUND", (ci, ri), (ci, ri), C(RP.HL_BG)))
                data.append(row)
            data.append([P(f'<font color="{MUTED}" size="6.5">Konum</font>', "cell")] + [
                P(f'<font color="{MUTED}" size="6.5">'
                  f'{_e(r["periods"][pk]["position"]["text"] if r["periods"][pk] and r["periods"][pk]["position"] else "—")}'
                  f'</font>', "cellr") for pk, _ in PV_PERIODS])
            t = grid_table(data, [width * 0.19] + [width * 0.27] * 3, extra=extra)
            return [head, t]

        cw = (W - 6 * mm) / 2
        cells = [pivot_table(k, n, u, cw) for k, n, u, _, _ in PV_INSTRUMENTS]
        if any(cells):
            grid = []
            for i in range(0, 4, 2):
                pair = [c or [P("", "cell")] for c in cells[i:i + 2]]
                grid.append(pair)
            gt = Table(grid, colWidths=[cw, cw], hAlign="LEFT", spaceBefore=2)
            gt.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                    ("RIGHTPADDING", (0, 0), (0, -1), 6 * mm),
                                    ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
            note = RP.source_note(pivots)
            story.append(KeepTogether([
                P("Pivot destek / direnç seviyeleri", "h2"),
                P("Klasik pivot; önceki günün, haftanın ve ayın en yüksek, en düşük ve kapanış "
                  "fiyatlarından hesaplanır. R = direnç, S = destek, P = pivot. Sarı hücreler "
                  "fiyatın arasında bulunduğu en yakın destek ve direnci gösterir. Gram TL "
                  "seviyeleri ons × USD/TL kapanışı ÷ 31,1035 ile türetilir."
                  + (f" {_e(note)}." if note else ""), "small"),
                Spacer(1, 3), gt]))

    # --- fiyat tablosu
    data = [["Varlık", "Fiyat", *[t for _, t in R.CHANGE_COLS]]]
    for key in R.TABLE_KEYS:
        label, unit, d, _ = METRICS[key]
        v = m[key]
        data.append([P(f"<b>{_e(label)}</b>", "cell"), R.money(v["value"], unit, d)]
                    + [P(_colored(R.pct(v["changes"][k], 1), v["changes"][k]), "cellr")
                       for k, _ in R.CHANGE_COLS])
    story.append(KeepTogether([P("Fiyatlar ve değişim", "h2"),
                               grid_table(data, [W * 0.25, W * 0.17] + [W * 0.116] * 5)]))
    rng = []
    for key in ("gram_gold_try", "gram_silver_try", "xau_usd", "xag_usd"):
        label, unit, d, _ = METRICS[key]
        v = m[key]
        if v["low30"] is not None:
            rng.append(f"{label}: {R.money(v['low30'], unit, d)} – {R.money(v['high30'], unit, d)}")
    if rng:
        story += [Spacer(1, 3), P("<b>Son 30 gün en düşük – en yüksek:</b> " + _e(" · ".join(rng)),
                                  "small")]

    # --- kuyumcu
    if snap.market:
        data = [["Ürün", "Alış", "Satış", "Değişim"]]
        for r in snap.market:
            data.append([r["name"], R.money(r["buy"], "₺"), R.money(r["sell"], "₺"),
                         P(_colored(R.pct(r["change"]), r["change"]), "cellr")])
        story.append(KeepTogether([P("Kuyumcu (Kapalıçarşı) fiyatları", "h2"),
                                   grid_table(data, [W * 0.40, W * 0.22, W * 0.22, W * 0.16])]))
        if snap.market_time:
            story.append(P(f"Kaynak: Truncgil Finans · güncelleme {_e(snap.market_time)}. "
                           "Kuyumcudan kuyumcuya fark gösterebilir.", "small"))

    # --- portföy
    if holdings:
        data = [["", "Değer", "Günlük fark"]]
        extra = []
        for i, r in enumerate(holdings, start=1):
            dtxt = "—" if r["diff"] is None else (("+" if r["diff"] > 0 else "") + R.money(r["diff"], "₺"))
            data.append([r["label"], R.money(r["value"], "₺"), P(_colored(dtxt, r["diff"]), "cellr")])
            if r.get("total"):
                extra.append(("FONTNAME", (0, i), (-1, i), FB))
        story.append(KeepTogether([P("Portföyüm (teorik gram fiyatıyla)", "h2"),
                                   grid_table(data, [W * 0.5, W * 0.25, W * 0.25], extra=extra)]))

    # --- grafik
    if chart_png:
        img = Image(io.BytesIO(chart_png))
        ratio = img.imageHeight / img.imageWidth
        img.drawWidth, img.drawHeight = W * 0.8, W * 0.8 * ratio
        story += [Spacer(1, 8), KeepTogether([P("Fiyat grafiği", "h2"), img])]

    # --- sinyal karnesi
    if an:
        rows = []
        periods = {}
        for key, metal, base, _ in SERIES:
            e = an["series"].get(key)
            if not e:
                continue
            for hz in HORIZONS:
                bt = e["backtest"].get(hz)
                if not bt or not bt.get("n"):
                    continue
                periods.setdefault(hz, (bt["start"], bt["end"]))

                def cell(s, base_):
                    if not s:
                        return P(f'<font color="{MUTED}">sinyal yok</font>', "cellr")
                    if s["n"] < RS.MIN_SIGNALS:
                        return P(f'<font color="{MUTED}">çok az ({s["n"]})</font>', "cellr")
                    if s["runs"] < 3:
                        return P(f'<font color="{MUTED}">tek dönem ({s["n"]} gün)</font>', "cellr")
                    edge = s["hit"] - base_
                    col = UP if edge >= 5 else DOWN if edge <= -5 else "#57534E"
                    warn = " ⚠" if s["eff_n"] < 10 or s["runs"] < 5 else ""
                    return P(f'<font color="{col}"><b>%{R.num(s["hit"], 0)}</b></font>'
                             f'<font color="{MUTED}"> / %{R.num(base_, 0)} · {s["n"]}{warn}</font>',
                             "cellr")
                rows.append([f"{metal} {base} · {HORIZONS[hz][0]}",
                             cell(bt["buy"], bt["base_up"]),
                             cell(bt["sell"], 100 - bt["base_up"])])
        if rows:
            per = ", ".join(f"{HORIZONS[h][0].lower()} {a[:7]}…{b[:7]}"
                            for h, (a, b) in periods.items())
            block = [P("Sinyal karnesi (geriye dönük test)", "h2"),
                     P(f"Aynı kurallar geçmişte her gün uygulandı (değerlendirilen dönem: {_e(per)}). "
                       "Biçim: <b>isabet</b> / rastgele (her gün işlem yapılsaydı) · sinyal günü "
                       "sayısı. AL için isabet = vade sonunda fiyat yükseldi; SAT için = düştü. "
                       "Vade: günlük 5, haftalık 20, aylık 60 işlem günü. ⚠ = bağımsız (örtüşmeyen) "
                       "örnek sayısı az. Bu test kuralların kendi geçmişi üzerindedir; gelecekteki "
                       "başarıyı garanti etmez.", "small"),
                     Spacer(1, 3),
                     grid_table([["Seri · vade", "AL sinyali", "SAT sinyali"]] + rows,
                                [W * 0.40, W * 0.30, W * 0.30])]
            story += [KeepTogether(block)]

    # --- yasal uyarı
    src = ", ".join(sorted(set(snap.sources.values()))) or "—"
    story += [Spacer(1, 10), P(
        "Gram fiyatlar ons fiyatı × USD/TL ÷ 31,1035 ile hesaplanan <b>teorik (has)</b> "
        f"değerlerdir; kuyumcu işçilik/makas farkı içermez. Veri kaynakları: {_e(src)}.<br/><br/>"
        "<b>Yasal uyarı:</b> Al-sat sinyalleri ve strateji önerileri, geçmiş fiyatlara uygulanan "
        "teknik göstergelerden (RSI, MACD, hareketli ortalamalar, Bollinger, momentum) otomatik "
        "olarak üretilir. Haber, faiz kararı, jeopolitik gelişme gibi temel etkenleri içermez ve "
        "geleceği garanti etmez. Burada yer alan bilgiler yatırım danışmanlığı kapsamında "
        "değildir (SPK mevzuatı); kararlarınızı kendi risk durumunuza göre veriniz.", "small")]

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont(FN, 7)
        canvas.setFillColor(C(MUTED))
        canvas.drawString(15 * mm, 9 * mm, f"Altın & Gümüş Günlük Rapor · {now:%d.%m.%Y %H:%M} TSİ"
                                           " · Yatırım tavsiyesi değildir")
        canvas.drawRightString(A4[0] - 15 * mm, 9 * mm, f"Sayfa {doc.page}")
        canvas.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=13 * mm, bottomMargin=15 * mm,
                            title=f"Altın & Gümüş Raporu {now:%d.%m.%Y}",
                            author="Altın & Gümüş Raporu", subject="Günlük fiyat, sinyal ve strateji raporu",
                            lang="tr-TR")
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


def pdf_filename(now: datetime) -> str:
    return f"altin-gumus-rapor-{now:%Y-%m-%d}.pdf"
