"""Sinyal panosu, strateji kartları ve sinyal karnesi (HTML + düz metin)."""
from __future__ import annotations

from html import escape as esc

from .signals import HORIZONS, SERIES

TONES = {  # yazı, arka plan
    "buy3": ("#FFFFFF", "#15803D"),
    "buy2": ("#14532D", "#BBF7D0"),
    "buy1": ("#365314", "#ECFCCB"),
    "flat": ("#44403C", "#E7E5E4"),
    "sell1": ("#78350F", "#FEF3C7"),
    "sell2": ("#7C2D12", "#FED7AA"),
    "sell3": ("#FFFFFF", "#B91C1C"),
}
F = "font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;"


def _num(x, d=2):
    if x is None:
        return "—"
    s = f"{x:,.{d}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def _money(x, unit):
    d = 2 if x is None or x < 1000 else 0
    return f"${_num(x, d)}" if unit == "$" else f"{_num(x, d)} ₺"


def badge(sig, small=False) -> str:
    if sig is None:
        return '<span style="color:#A8A29E;font-size:12px;">Yetersiz veri</span>'
    fg, bg = TONES[sig.tone]
    fs = "11px" if small else "12px"
    return (f'<span style="display:inline-block;background:{bg};color:{fg};border-radius:5px;'
            f'padding:3px 7px;font-size:{fs};font-weight:700;white-space:nowrap;">'
            f'{esc(sig.short)}</span>'
            f'<span style="font-size:10px;color:#78716C;white-space:nowrap;"> {sig.score:+.0f}</span>')


MIN_SIGNALS = 20  # bundan az sinyal varsa isabet oranı gösterilmez


def confidence(rel) -> str:
    if rel is None:
        return ""
    if rel.get("none"):
        return "Bu yönde bir sinyal son 5 yılda hiç oluşmadı; isabeti ölçülemiyor."
    if rel["n"] < MIN_SIGNALS:
        return (f"Bu sinyal geçmişte çok nadir oluştu ({rel['n']} gün); "
                "isabet oranı anlamlı değil.")
    if rel["runs"] < 3:
        return (f"Bu sinyal geçmişte yalnızca {rel['runs']} kesintisiz dönemde oluştu "
                f"({rel['n']} gün); isabet oranı anlamlı değil.")
    if rel["eff_n"] < 10 or rel["runs"] < 5:
        c = "çok düşük güven (az sayıda bağımsız örnek)"
    elif rel["eff_n"] < 30:
        c = "düşük güven"
    else:
        c = "orta güven"
    if rel["edge"] >= 5:
        e = "rastgeleden iyi"
    elif rel["edge"] <= -5:
        e = "rastgeleden kötü"
    else:
        e = "rastgeleye yakın"
    return (f"Geçmiş isabet %{_num(rel['hit'], 0)} (rastgele %{_num(rel['base'], 0)}, "
            f"{rel['n']} gün) – {e}, {c}. Sinyal sonrası ort. getiri "
            f"%{_num(rel['avg'], 1)} (tüm günler %{_num(rel['base_avg'], 1)}).")


def headline(an: dict, hz: str = "h") -> str:
    """E-posta konusu için kısa özet: Altın: Orta Al · Gümüş: Nötr."""
    parts = []
    for key, metal in (("gram_gold_try", "Altın"), ("gram_silver_try", "Gümüş")):
        e = an["series"].get(key)
        s = e and e["signals"].get(hz)
        if s:
            parts.append(f"{metal}: {s.short}")
    return " · ".join(parts)


def _levels(plan, unit) -> str:
    m = lambda x: _money(x, unit)  # noqa: E731
    if plan["buy_side"]:
        return (f"Alım bölgesi: {m(plan['support'])} – {m(plan['price'])} · "
                f"Zarar-kes: {m(plan['stop'])} · Hedef: {m(plan['target'])}")
    if plan["sell_side"]:
        return (f"Yeniden alım bölgesi: {m(plan['support'])} ve altı · "
                f"Tepkide azaltma bölgesi: {m(plan['price'])} – {m(plan['resistance'])} · "
                f"Trend dönüşü için: {m(plan['resistance'])} üzerinde kapanış")
    return f"Destek: {m(plan['support'])} · Direnç: {m(plan['resistance'])}"


def _top_factors(sig, k=3):
    fs = sorted(sig.factors, key=lambda f: -abs(f.score * f.weight))
    return [f for f in fs if abs(f.score) > 0][:k] or fs[:1]


def _caution(e, hz) -> str | None:
    rel, sig = e["rel"].get(hz), e["signals"].get(hz)
    if not rel or not sig or rel.get("none") or rel["n"] < MIN_SIGNALS:
        return None
    if rel["edge"] > 0:
        return None
    if sig.score <= -10:
        msg = ("Dikkat: Bu seride ve vadede SAT sinyalleri geçmişte rastgele tahminden "
               "daha iyi sonuç vermedi. Satmak yerine yeni alımı ertelemek daha temkinli olabilir.")
        if e["unit"] == "₺":
            msg += " (TL bazında kur artışı fiyatı çoğu dönemde yukarı itti.)"
        return msg
    return ("Dikkat: Bu seride ve vadede AL sinyalleri geçmişte rastgele tahminden daha iyi "
            "sonuç vermedi; tek başına karar aracı olarak kullanmayın.")


# --------------------------------------------------------------------- HTML

def html_panel(an: dict) -> str:
    th = ("padding:7px 4px;border-bottom:2px solid #E5E7EB;font-size:11px;color:#6B7280;"
          "font-weight:600;text-align:center;")
    td = "padding:8px 4px;border-bottom:1px solid #F1F1F1;text-align:center;"
    p = [f'<tr><td class="pad" style="padding:16px 24px 0;"><div style="font-size:16px;'
         f'font-weight:700;margin-bottom:2px;">📊 Al-Sat Sinyalleri</div>'
         f'<div style="font-size:12px;color:#78716C;margin-bottom:6px;">Günlük: 1-5 gün · '
         f'Haftalık: 1-4 hafta · Aylık: 1-3 ay vade. Skor -100 (güçlü sat) … +100 (güçlü al).</div>'
         f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
         f'style="border-collapse:collapse;font-size:13px;"><tr>'
         f'<th style="{th}text-align:left;"></th>'
         + "".join(f'<th style="{th}">{esc(HORIZONS[h][0])}</th>' for h in HORIZONS) + "</tr>"]
    for key, metal, base, _ in SERIES:
        e = an["series"].get(key)
        p.append(f'<tr><td style="{td}text-align:left;white-space:nowrap;"><b>{esc(metal)}</b>'
                 f'<br><span style="font-size:11px;color:#78716C;">{esc(base)}</span></td>')
        for hz in HORIZONS:
            p.append(f'<td style="{td}">{badge(e and e["signals"].get(hz), small=True)}</td>')
        p.append("</tr>")
    p.append("</table>")
    if an["changes"]:
        p.append('<div style="font-size:12px;margin-top:8px;background:#EFF6FF;border-radius:6px;'
                 'padding:8px 10px;color:#1E3A8A;"><b>🔔 Sinyal değişiklikleri:</b><br>'
                 + "<br>".join(esc(c) for c in an["changes"]) + "</div>")
    p.append("</td></tr>")
    return "".join(p)


def html_strategy(an: dict) -> str:
    out = []
    for key, other in (("gram_gold_try", "xau_usd"), ("gram_silver_try", "xag_usd")):
        e = an["series"].get(key)
        if not e:
            continue
        o = an["series"].get(other)
        out.append(f'<tr><td class="pad" style="padding:18px 24px 0;">'
                   f'<div style="font-size:16px;font-weight:700;">'
                   f'{"🟡" if e["metal"] == "Altın" else "⚪"} {esc(e["metal"])} – Strateji önerisi</div>'
                   f'<div style="font-size:12px;color:#78716C;margin-bottom:6px;">'
                   f'Gram TL fiyatı ({esc(_money(e["price"], "₺"))}) üzerinden</div>')
        for hz in HORIZONS:
            sig, plan = e["signals"].get(hz), e["plans"].get(hz)
            out.append('<div style="border:1px solid #E7E5E4;border-radius:8px;padding:10px 12px;'
                       'margin-bottom:8px;">')
            out.append(f'<div style="margin-bottom:4px;"><span style="font-size:13px;font-weight:700;">'
                       f'{esc(HORIZONS[hz][0])}</span> &nbsp;{badge(sig)}</div>')
            if not sig:
                out.append('<div style="font-size:12px;color:#78716C;">Bu vade için henüz yeterli '
                           'geçmiş veri yok.</div></div>')
                continue
            out.append(f'<div style="font-size:13px;line-height:1.5;">{esc(plan["action"])}</div>')
            out.append(f'<div style="font-size:12px;color:#44403C;margin-top:5px;line-height:1.5;">'
                       f'<b>Seviyeler:</b> {esc(_levels(plan, "₺"))}</div>')
            reasons = "".join(
                f'<li><span style="color:{"#15803D" if f.score > 0 else "#B91C1C" if f.score < 0 else "#6B7280"};">'
                f'{"▲" if f.score > 0 else "▼" if f.score < 0 else "■"}</span> {esc(f.text)}</li>'
                for f in _top_factors(sig))
            out.append(f'<ul style="margin:5px 0 0;padding-left:16px;font-size:12px;color:#57534E;'
                       f'line-height:1.5;">{reasons}</ul>')
            conf = confidence(e["rel"].get(hz))
            if conf:
                out.append(f'<div style="font-size:11px;color:#78716C;margin-top:4px;">{esc(conf)}</div>')
            caution = _caution(e, hz)
            if caution:
                out.append(f'<div style="font-size:12px;color:#92400E;margin-top:4px;">⚠️ {esc(caution)}</div>')
            out.append('</div>')
        if o:
            ons = " · ".join(f"{HORIZONS[h][0]}: {o['signals'][h].short if o['signals'].get(h) else '—'}"
                             for h in HORIZONS)
            out.append(f'<div style="font-size:12px;color:#57534E;">Küresel (ons $) görünüm: '
                       f'{esc(ons)}</div>')
        if e.get("vol"):
            out.append(f'<div style="font-size:12px;color:#57534E;margin-top:2px;">Yıllık oynaklık '
                       f'%{_num(e["vol"]["annual"], 0)}. {esc(e["vol"]["text"])}</div>')
        out.append('</td></tr>')

    # genel değerlendirme
    notes = []
    if an.get("ratio"):
        r = an["ratio"]
        notes.append(f'<b>Altın/Gümüş rasyosu {_num(r["ratio"], 1)}</b> (1 yıllık ort. '
                     f'{_num(r["mean"], 1)}). {esc(r["text"])}')
    if an.get("fx"):
        notes.append(f'<b>Kur etkisi:</b> {esc(an["fx"]["text"])}')
    if notes:
        out.append('<tr><td class="pad" style="padding:14px 24px 0;"><div style="background:#FAFAF9;'
                   'border:1px solid #E7E5E4;border-radius:8px;padding:10px 12px;font-size:12px;'
                   'line-height:1.6;color:#44403C;"><div style="font-size:14px;font-weight:700;'
                   'color:#111827;margin-bottom:4px;">⚖️ Dağılım ve genel değerlendirme</div>'
                   + "<br>".join(notes) + "</div></td></tr>")
    return "".join(out)


def html_scorecard(an: dict) -> str:
    th = ("padding:6px 4px;border-bottom:2px solid #E5E7EB;font-size:11px;color:#6B7280;"
          "font-weight:600;text-align:right;")
    td = "padding:6px 4px;border-bottom:1px solid #F1F1F1;font-size:11px;text-align:right;"

    def cell(st, base):
        if not st:
            return '<span style="color:#A8A29E;">sinyal yok</span>'
        if st["n"] < MIN_SIGNALS:
            return f'<span style="color:#A8A29E;">çok az ({st["n"]})</span>'
        if st["runs"] < 3:
            return f'<span style="color:#A8A29E;">tek dönem ({st["n"]} gün)</span>'
        edge = st["hit"] - base
        col = "#15803D" if edge >= 5 else "#B91C1C" if edge <= -5 else "#57534E"
        warn = " ⚠" if st["eff_n"] < 10 or st["runs"] < 5 else ""
        return (f'<span style="color:{col};font-weight:600;">%{_num(st["hit"], 0)}</span>'
                f'<span style="color:#78716C;"> / %{_num(base, 0)} · {st["n"]}{warn}</span>')

    rows, periods = [], {}
    for key, metal, base, _ in SERIES:
        e = an["series"].get(key)
        if not e:
            continue
        for hz in HORIZONS:
            bt = e["backtest"].get(hz)
            if not bt or not bt.get("n"):
                continue
            periods.setdefault(hz, (bt["start"], bt["end"]))
            rows.append(f'<tr><td style="{td}text-align:left;white-space:nowrap;">{esc(metal)} '
                        f'{esc(base)} · {esc(HORIZONS[hz][0])}</td>'
                        f'<td style="{td}">{cell(bt["buy"], bt["base_up"])}</td>'
                        f'<td style="{td}">{cell(bt["sell"], 100 - bt["base_up"])}</td></tr>')
    if not rows:
        return ""
    per = ", ".join(f"{HORIZONS[h][0].lower()} {a[:7]}…{b[:7]}" for h, (a, b) in periods.items())
    return (f'<tr><td class="pad" style="padding:18px 24px 0;"><div style="font-size:15px;'
            f'font-weight:700;">🧪 Sinyal karnesi (geriye dönük test)</div>'
            f'<div style="font-size:11px;color:#78716C;margin:2px 0 6px;line-height:1.5;">'
            f'Aynı kurallar geçmişte her gün uygulandı (değerlendirilen dönem: {esc(per)}). '
            f'Biçim: <b>isabet</b> / '
            f'rastgele (her gün işlem yapılsaydı) · sinyal günü sayısı. AL için isabet = vade sonunda '
            f'fiyat yükseldi; SAT için = düştü. Vade: günlük 5, haftalık 20, aylık 60 işlem günü. '
            f'⚠ = bağımsız (örtüşmeyen) örnek sayısı az, sonuç güvenilir değil. Bu test '
            f'kuralların kendi geçmişi üzerindedir; gelecekteki başarıyı garanti etmez.</div>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            f'style="border-collapse:collapse;"><tr><th style="{th}text-align:left;">Seri · vade</th>'
            f'<th style="{th}">AL sinyali</th><th style="{th}">SAT sinyali</th></tr>'
            + "".join(rows) + "</table></td></tr>")


# --------------------------------------------------------------------- metin

def text_sections(an: dict) -> str:
    L = ["AL-SAT SİNYALLERİ (Günlük / Haftalık / Aylık)"]
    for key, metal, base, _ in SERIES:
        e = an["series"].get(key)
        cells = []
        for hz in HORIZONS:
            s = e and e["signals"].get(hz)
            cells.append(f"{s.short} ({s.score:+.0f})" if s else "—")
        L.append(f"{metal + ' ' + base:<16}" + " / ".join(cells))
    if an["changes"]:
        L += ["", "Sinyal değişiklikleri:"] + [f"  - {c}" for c in an["changes"]]
    for key in ("gram_gold_try", "gram_silver_try"):
        e = an["series"].get(key)
        if not e:
            continue
        L += ["", f"{e['metal'].upper()} – STRATEJİ (gram TL)"]
        for hz in HORIZONS:
            s, pl = e["signals"].get(hz), e["plans"].get(hz)
            if not s:
                L.append(f"  {HORIZONS[hz][0]}: yetersiz veri")
                continue
            L.append(f"  {HORIZONS[hz][0]}: {s.label} ({s.score:+.0f}) – {pl['action']}")
            L.append(f"    {_levels(pl, '₺')}")
            for f in _top_factors(s):
                L.append(f"    • {f.text}")
            conf = confidence(e["rel"].get(hz))
            if conf:
                L.append(f"    {conf}")
            c = _caution(e, hz)
            if c:
                L.append(f"    ⚠️ {c}")
    if an.get("ratio"):
        L += ["", f"Altın/Gümüş rasyosu {_num(an['ratio']['ratio'], 1)}: {an['ratio']['text']}"]
    if an.get("fx"):
        L.append(an["fx"]["text"])
    return "\n".join(L)
