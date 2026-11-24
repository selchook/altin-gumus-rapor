"""Raporun HTML (e-posta uyumlu, satır içi CSS) ve düz metin hâli."""
from __future__ import annotations

import html as _html
from datetime import datetime

from .history import METRICS

AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz",
         "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]

UP, DOWN, FLAT = "#15803D", "#B91C1C", "#6B7280"

TABLE_KEYS = ["gram_gold_try", "xau_usd", "gram_gold_eur",
              "gram_silver_try", "xag_usd",
              "usd_try", "eur_try", "gold_silver_ratio"]
CHANGE_COLS = [("1g", "Günlük"), ("1h", "Haftalık"), ("1a", "Aylık"),
               ("ytd", "Yılbaşı"), ("1y", "1 Yıl")]


# ------------------------------------------------------------ biçimlendirme

def num(x, d=2) -> str:
    """Türkçe sayı biçimi: 1.234,56"""
    if x is None:
        return "—"
    s = f"{x:,.{d}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def money(x, unit, d=2) -> str:
    if x is None:
        return "—"
    if unit == "$":
        return f"${num(x, d)}"
    if unit == "€":
        return f"{num(x, d)} €"
    if unit == "₺":
        return f"{num(x, d)} ₺"
    return num(x, d)


def pct(x, d=2) -> str:
    if x is None:
        return "—"
    if abs(x) < 0.005:
        return f"%{num(0, d)}"
    arrow = "▲" if x > 0 else "▼"
    return f"{arrow} %{num(abs(x), d)}"


def color(x) -> str:
    if x is None or abs(x) < 0.005:
        return FLAT
    return UP if x > 0 else DOWN


def tr_date(dt: datetime) -> str:
    return f"{dt.day} {AYLAR[dt.month - 1]} {dt.year}, {GUNLER[dt.weekday()]}"


def _cls(k) -> str:
    """Dar ekranda (telefon) gizlenecek sütunlar."""
    return "sm-hide" if k in ("ytd", "1y") else ""


def esc(s) -> str:
    return _html.escape(str(s))


# ------------------------------------------------------------------ içerik

def alerts(m: dict, threshold: float) -> list[str]:
    out = []
    for key in ("gram_gold_try", "xau_usd", "gram_silver_try", "xag_usd"):
        c = m[key]["changes"]["1g"]
        if c is not None and abs(c) >= threshold:
            yon = "yükseldi" if c > 0 else "düştü"
            out.append(f"{METRICS[key][0]} son kayda göre %{num(abs(c))} {yon}.")
    return out


def subject(m: dict, now: datetime, has_alert: bool, headline: str = "",
            changed: bool = False) -> str:
    g, s = m["gram_gold_try"], m["gram_silver_try"]
    parts = [f"Gram altın {money(g['value'], '₺', 0)}"]
    if g["changes"]["1g"] is not None:
        parts[-1] += f" {pct(g['changes']['1g'], 1)}"
    if s["value"] is not None:
        parts.append(f"Gümüş {money(s['value'], '₺')}"
                     + (f" {pct(s['changes']['1g'], 1)}" if s["changes"]["1g"] is not None else ""))
    prefix = ("⚠️ " if has_alert else "") + ("🔔 " if changed else "")
    head = f"{headline} (haftalık) | " if headline else ""
    return f"{prefix}{head}" + " · ".join(parts) + f" – {now:%d.%m.%Y}"


def holdings_rows(m: dict, holdings: dict) -> list[dict]:
    rows = []
    for key, label in (("gram_gold_try", "Altın"), ("gram_silver_try", "Gümüş")):
        grams = holdings.get(key)
        if not grams:
            continue
        val, prev = m[key]["value"], m[key]["prev"]
        rows.append({
            "label": f"{label} ({num(grams, 2)} g)",
            "value": val * grams if val is not None else None,
            "diff": (val - prev) * grams if (val is not None and prev is not None) else None,
        })
    if len(rows) > 1:
        tv = sum(r["value"] for r in rows if r["value"] is not None)
        diffs = [r["diff"] for r in rows if r["diff"] is not None]
        rows.append({"label": "Toplam", "value": tv,
                     "diff": sum(diffs) if diffs else None, "total": True})
    return rows


def render_html(*, m: dict, now: datetime, snap, notes: list[str], alert_lines: list[str],
                holdings: list[dict], chart_cid: str | None,
                signals_top: str = "", signals_bottom: str = "") -> str:
    F = "font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;"
    td = "padding:7px 5px;border-bottom:1px solid #F1F1F1;"
    th = ("padding:7px 5px;border-bottom:2px solid #E5E7EB;font-size:11px;"
          "color:#6B7280;font-weight:600;text-align:right;white-space:nowrap;")
    p = []
    a = p.append

    a(f'<!doctype html><html lang="tr"><head><meta charset="utf-8">'
      f'<meta name="viewport" content="width=device-width,initial-scale=1">'
      f'<title>Altın & Gümüş Raporu</title>'
      f'<style>@media only screen and (max-width:520px){{'
      f'.sm-hide{{display:none !important;}}.pad{{padding-left:12px !important;'
      f'padding-right:12px !important;}}.big{{font-size:18px !important;}}}}</style>'
      f'</head>'
      f'<body style="margin:0;padding:0;background:#F5F5F4;{F}color:#111827;">'
      f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
      f'style="background:#F5F5F4;"><tr><td align="center" style="padding:16px 8px;">'
      f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
      f'style="max-width:680px;background:#FFFFFF;border-radius:10px;overflow:hidden;'
      f'border:1px solid #E7E5E4;">')

    # Başlık
    a(f'<tr><td style="background:#1C1917;padding:20px 24px;">'
      f'<div style="font-size:20px;font-weight:700;color:#FBBF24;">Altın & Gümüş Günlük Rapor</div>'
      f'<div style="font-size:12px;color:#A8A29E;">Fiyatlar · Al-sat sinyalleri · Strateji</div>'
      f'<div style="font-size:13px;color:#D6D3D1;margin-top:4px;">'
      f'{esc(tr_date(now))} · {now:%H:%M} (TSİ)</div></td></tr>')

    # Uyarılar
    if alert_lines:
        items = "".join(f"<li>{esc(x)}</li>" for x in alert_lines)
        a(f'<tr><td class="pad" style="padding:14px 24px 0;"><div style="background:#FEF3C7;'
          f'border:1px solid #F59E0B;border-radius:8px;padding:10px 14px;font-size:14px;">'
          f'<b>⚠️ Dikkat: sert hareket</b><ul style="margin:6px 0 0;padding-left:18px;">'
          f'{items}</ul></div></td></tr>')
    for n in notes:
        a(f'<tr><td class="pad" style="padding:12px 24px 0;"><div style="background:#F3F4F6;'
          f'border-radius:8px;padding:9px 14px;font-size:13px;color:#374151;">'
          f'ℹ️ {esc(n)}</div></td></tr>')

    # Özet kartlar
    cards = [("gram_gold_try", "#FEF9C3"), ("gram_silver_try", "#F3F4F6"),
             ("xau_usd", "#FEF9C3"), ("xag_usd", "#F3F4F6")]
    a('<tr><td class="pad" style="padding:16px 18px 4px;"><table role="presentation" width="100%" '
      'cellpadding="0" cellspacing="0"><tr>')
    for i, (key, bg) in enumerate(cards):
        label, unit, d, _ = METRICS[key]
        v = m[key]
        c = v["changes"]["1g"]
        if i == 2:
            a('</tr><tr>')
        a(f'<td width="50%" style="padding:6px;"><div style="background:{bg};border-radius:8px;'
          f'padding:12px 14px;"><div style="font-size:12px;color:#57534E;">{esc(label)}</div>'
          f'<div class="big" style="font-size:22px;font-weight:700;margin-top:2px;white-space:nowrap;">'
          f'{esc(money(v["value"], unit, d))}</div>'
          f'<div style="font-size:13px;font-weight:600;color:{color(c)};">{esc(pct(c))}'
          f'<span style="color:#78716C;font-weight:400;"> günlük</span></div></div></td>')
    a('</tr></table></td></tr>')

    # Sinyaller ve strateji
    a(signals_top)

    # Detay tablosu
    a(f'<tr><td class="pad" style="padding:12px 24px 0;"><div style="font-size:15px;font-weight:700;'
      f'margin-bottom:6px;">Fiyatlar ve değişim</div>'
      f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
      f'style="font-size:13px;border-collapse:collapse;"><tr>'
      f'<th style="{th}text-align:left;">Varlık</th><th style="{th}">Fiyat</th>'
      + "".join(f'<th class="{_cls(k)}" style="{th}">{esc(t)}</th>' for k, t in CHANGE_COLS)
      + '</tr>')
    for key in TABLE_KEYS:
        label, unit, d, _ = METRICS[key]
        v = m[key]
        a(f'<tr><td style="{td}font-weight:600;">{esc(label)}</td>'
          f'<td style="{td}text-align:right;white-space:nowrap;">{esc(money(v["value"], unit, d))}</td>')
        for k, _ in CHANGE_COLS:
            c = v["changes"][k]
            a(f'<td class="{_cls(k)}" style="{td}text-align:right;white-space:nowrap;'
              f'color:{color(c)};">{esc(pct(c, 1))}</td>')
        a('</tr>')
    a('</table>')
    # 30 günlük aralık
    rng = []
    for key in ("gram_gold_try", "gram_silver_try", "xau_usd", "xag_usd"):
        label, unit, d, _ = METRICS[key]
        v = m[key]
        if v["low30"] is not None:
            rng.append(f'{esc(label)}: {esc(money(v["low30"], unit, d))} – '
                       f'{esc(money(v["high30"], unit, d))}')
    if rng:
        a(f'<div style="font-size:12px;color:#57534E;margin-top:8px;line-height:1.6;">'
          f'<b>Son 30 gün en düşük – en yüksek:</b><br>{"<br>".join(rng)}</div>')
    a('</td></tr>')

    # Kuyumcu fiyatları
    if snap.market:
        a(f'<tr><td class="pad" style="padding:18px 24px 0;"><div style="font-size:15px;font-weight:700;'
          f'margin-bottom:6px;">Kuyumcu (Kapalıçarşı) fiyatları</div>'
          f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
          f'style="font-size:13px;border-collapse:collapse;"><tr>'
          f'<th style="{th}text-align:left;">Ürün</th><th style="{th}">Alış</th>'
          f'<th style="{th}">Satış</th><th style="{th}">Değişim</th></tr>')
        for r in snap.market:
            a(f'<tr><td style="{td}">{esc(r["name"])}</td>'
              f'<td style="{td}text-align:right;white-space:nowrap;">{esc(money(r["buy"], "₺"))}</td>'
              f'<td style="{td}text-align:right;white-space:nowrap;">{esc(money(r["sell"], "₺"))}</td>'
              f'<td style="{td}text-align:right;white-space:nowrap;color:{color(r["change"])};">'
              f'{esc(pct(r["change"]))}</td></tr>')
        a('</table>')
        if snap.market_time:
            a(f'<div style="font-size:11px;color:#78716C;margin-top:4px;">'
              f'Kaynak: Truncgil Finans · güncelleme {esc(snap.market_time)}. '
              f'Kuyumcudan kuyumcuya fark gösterebilir.</div>')
        a('</td></tr>')

    # Portföy
    if holdings:
        a(f'<tr><td class="pad" style="padding:18px 24px 0;"><div style="font-size:15px;font-weight:700;'
          f'margin-bottom:6px;">Portföyüm (teorik gram fiyatıyla)</div>'
          f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
          f'style="font-size:13px;border-collapse:collapse;"><tr>'
          f'<th style="{th}text-align:left;"></th><th style="{th}">Değer</th>'
          f'<th style="{th}">Günlük fark</th></tr>')
        for r in holdings:
            fw = "font-weight:700;" if r.get("total") else ""
            dcol = color(r["diff"])
            dtxt = "—" if r["diff"] is None else (("+" if r["diff"] > 0 else "") + money(r["diff"], "₺"))
            a(f'<tr><td style="{td}{fw}">{esc(r["label"])}</td>'
              f'<td style="{td}{fw}text-align:right;">{esc(money(r["value"], "₺"))}</td>'
              f'<td style="{td}{fw}text-align:right;color:{dcol};">{esc(dtxt)}</td></tr>')
        a('</table></td></tr>')

    # Grafik
    if chart_cid:
        a(f'<tr><td class="pad" style="padding:18px 24px 0;"><img src="cid:{chart_cid}" width="632" '
          f'alt="Gram altın ve gümüş fiyat grafiği" style="width:100%;max-width:632px;'
          f'height:auto;display:block;border:0;"></td></tr>')

    # Sinyal karnesi
    a(signals_bottom)

    # Alt bilgi
    src = ", ".join(sorted(set(snap.sources.values()))) or "—"
    ref = m["_ref_dates"]["1g"]
    ref_txt = f" Günlük değişim {esc(ref)} tarihli kayda göredir." if ref else ""
    a(f'<tr><td class="pad" style="padding:20px 24px 22px;font-size:11px;color:#78716C;line-height:1.6;">'
      f'<hr style="border:0;border-top:1px solid #E7E5E4;margin:0 0 12px;">'
      f'Gram fiyatlar ons fiyatı × USD/TL ÷ 31,1035 ile hesaplanan <b>teorik (has)</b> '
      f'değerlerdir; kuyumcu işçilik/makas farkı içermez.{ref_txt}<br>'
      f'Veri kaynakları: {esc(src)}.<br><br>'
      f'<b>Yasal uyarı:</b> Al-sat sinyalleri ve strateji önerileri, geçmiş fiyatlara '
      f'uygulanan teknik göstergelerden (RSI, MACD, hareketli ortalamalar, Bollinger, '
      f'momentum) otomatik olarak üretilir. Haber, faiz kararı, jeopolitik gelişme gibi '
      f'temel etkenleri içermez ve geleceği garanti etmez. Burada yer alan bilgiler '
      f'yatırım danışmanlığı kapsamında değildir (SPK mevzuatı); kararlarınızı kendi risk '
      f'durumunuza göre veriniz.</td></tr>')
    a('</table></td></tr></table></body></html>')
    return "".join(p)


def render_text(*, m: dict, now: datetime, snap, notes, alert_lines, holdings,
                signals_text: str = "") -> str:
    L = [f"ALTIN & GÜMÜŞ GÜNLÜK RAPOR – {tr_date(now)} {now:%H:%M} (TSİ)", ""]
    for x in alert_lines:
        L.append(f"⚠️ {x}")
    for n in notes:
        L.append(f"ℹ️ {n}")
    if alert_lines or notes:
        L.append("")
    if signals_text:
        L += [signals_text, ""]
    head = "Günlük / Haftalık / Aylık / Yılbaşı / 1 Yıl"
    L.append(f"{'Varlık':<24}{'Fiyat':>16}   {head}")
    for key in TABLE_KEYS:
        label, unit, d, _ = METRICS[key]
        v = m[key]
        ch = " / ".join(pct(v["changes"][k], 1) for k, _ in CHANGE_COLS)
        L.append(f"{label:<24}{money(v['value'], unit, d):>16}   {ch}")
    if snap.market:
        L += ["", "KUYUMCU FİYATLARI (Alış / Satış)"]
        for r in snap.market:
            L.append(f"{r['name']:<26}{money(r['buy'], '₺'):>16} / {money(r['sell'], '₺')}")
    if holdings:
        L += ["", "PORTFÖYÜM"]
        for r in holdings:
            d = "—" if r["diff"] is None else money(r["diff"], "₺")
            L.append(f"{r['label']:<26}{money(r['value'], '₺'):>16}  (günlük {d})")
    L += ["", "Gram fiyatlar teorik (has) değerdir. Sinyaller teknik göstergelerden otomatik "
          "üretilir; yatırım tavsiyesi değildir."]
    return "\n".join(L)
