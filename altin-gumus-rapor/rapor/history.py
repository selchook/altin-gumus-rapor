"""Günlük fiyat geçmişi (data/history.csv) ve değişim hesapları."""
from __future__ import annotations

import csv
import os
from datetime import date, timedelta

from . import OUNCE_GRAMS

FIELDS = ["date", "xau_usd", "xag_usd", "usd_try", "eur_try", "source"]


def _num(v):
    if v in (None, ""):
        return None
    try:
        return float(v)
    except ValueError:
        return None


def load(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if not r.get("date"):
                continue
            rows.append({
                "date": r["date"],
                **{k: _num(r.get(k)) for k in FIELDS[1:5]},
                "source": r.get("source") or "",
            })
    rows.sort(key=lambda r: r["date"])
    return rows


def save(path: str, rows: list[dict]) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    rows = sorted(rows, key=lambda r: r["date"])
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in FIELDS})
    os.replace(tmp, path)  # yarım yazılmış dosya kalmasın


def upsert(rows: list[dict], row: dict) -> list[dict]:
    """Aynı güne ait kayıt varsa günceller, yoksa ekler."""
    out = [r for r in rows if r["date"] != row["date"]]
    out.append(row)
    out.sort(key=lambda r: r["date"])
    return out


def merge_backfill(rows: list[dict], backfill: list[dict]) -> list[dict]:
    """Geçmişte olmayan günleri ekler; var olan kayıtlara dokunmaz."""
    have = {r["date"] for r in rows}
    return sorted(rows + [b for b in backfill if b["date"] not in have],
                  key=lambda r: r["date"])


SIGNAL_FIELDS = ["date", "series", "horizon", "score", "label", "price"]


def save_signals(path: str, analysis: dict) -> None:
    """Günün sinyallerini data/signals.csv'ye yazar (aynı gün tekrar çalışırsa günceller).
    Bu kayıt, sinyallerin gerçek (ileriye dönük) başarısını sonradan ölçmeye yarar."""
    # Kayıt tarihi, sinyalin hesaplandığı son veri günüdür (hafta sonu çalışmaları
    # Cuma sinyalini tekrar yazmaz, sadece günceller).
    new = []
    for key, e in analysis["series"].items():
        if not e:
            continue
        for hz, sig in e["signals"].items():
            if sig is None:
                continue
            new.append({"date": e["date"], "series": key, "horizon": hz,
                        "score": round(sig.score, 1), "label": sig.label,
                        "price": round(e["price"], 4)})
    keys = {(r["date"], r["series"], r["horizon"]) for r in new}
    old = []
    if os.path.exists(path):
        with open(path, newline="", encoding="utf-8") as f:
            old = [r for r in csv.DictReader(f)
                   if (r.get("date"), r.get("series"), r.get("horizon")) not in keys]
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=SIGNAL_FIELDS)
        w.writeheader()
        for r in sorted(old + new, key=lambda r: (r["date"], r["series"], r["horizon"])):
            w.writerow({k: r.get(k, "") for k in SIGNAL_FIELDS})
    os.replace(tmp, path)


# ------------------------------------------------------------------ metrikler

def _mul(*xs):
    if any(x is None for x in xs):
        return None
    out = 1.0
    for x in xs:
        out *= x
    return out


METRICS = {
    # anahtar: (etiket, birim, ondalık, hesaplama)
    "gram_gold_try": ("Gram Altın", "₺", 2,
                      lambda r: _mul(r["xau_usd"], r["usd_try"], 1 / OUNCE_GRAMS)),
    "xau_usd":       ("Ons Altın", "$", 2, lambda r: r["xau_usd"]),
    "gram_silver_try": ("Gram Gümüş", "₺", 2,
                        lambda r: _mul(r["xag_usd"], r["usd_try"], 1 / OUNCE_GRAMS)),
    "xag_usd":       ("Ons Gümüş", "$", 2, lambda r: r["xag_usd"]),
    "gram_gold_eur": ("Gram Altın (EUR)", "€", 2,
                      lambda r: _mul(r["xau_usd"], r["usd_try"], 1 / OUNCE_GRAMS,
                                     1 / r["eur_try"] if r["eur_try"] else None)),
    "usd_try":       ("Dolar / TL", "₺", 4, lambda r: r["usd_try"]),
    "eur_try":       ("Euro / TL", "₺", 4, lambda r: r["eur_try"]),
    "gold_silver_ratio": ("Altın / Gümüş Rasyosu", "", 2,
                          lambda r: (r["xau_usd"] / r["xag_usd"])
                          if r["xau_usd"] and r["xag_usd"] else None),
}


def metric(row: dict, key: str):
    try:
        return METRICS[key][3](row)
    except (TypeError, ZeroDivisionError, KeyError):
        return None


def _on_or_before(rows, day: date):
    """`day` veya öncesindeki en son kayıt."""
    best = None
    for r in rows:
        if r["date"] <= day.isoformat():
            best = r
        else:
            break
    return best


def _pct(now, then):
    if now is None or then in (None, 0):
        return None
    return (now / then - 1) * 100


def compute(rows: list[dict], today: date) -> dict:
    """Bugünkü satıra göre tüm metriklerin değer ve değişimlerini hesaplar."""
    cur = next((r for r in rows if r["date"] == today.isoformat()), None)
    if cur is None:
        raise ValueError("bugünün kaydı yok")
    past = [r for r in rows if r["date"] < today.isoformat()]

    refs = {
        "1g": past[-1] if past else None,
        "1h": _on_or_before(past, today - timedelta(days=7)),
        "1a": _on_or_before(past, today - timedelta(days=30)),
        "1y": _on_or_before(past, today - timedelta(days=365)),
        "ytd": _on_or_before(past, date(today.year - 1, 12, 31)),
    }
    # 1 yıl / yılbaşı için yeterince eski veri yoksa boş bırak
    first = rows[0]["date"]
    if refs["1y"] is None or first > (today - timedelta(days=372)).isoformat():
        refs["1y"] = None
    if refs["ytd"] is not None and refs["ytd"]["date"] < f"{today.year - 1}-12-20":
        refs["ytd"] = None

    window30 = [r for r in rows if r["date"] >= (today - timedelta(days=30)).isoformat()]
    out = {}
    for key in METRICS:
        now = metric(cur, key)
        vals30 = [v for v in (metric(r, key) for r in window30) if v is not None]
        out[key] = {
            "value": now,
            "changes": {k: _pct(now, metric(ref, key) if ref else None)
                        for k, ref in refs.items()},
            "prev": metric(refs["1g"], key) if refs["1g"] else None,
            "low30": min(vals30) if vals30 else None,
            "high30": max(vals30) if vals30 else None,
        }
    out["_ref_dates"] = {k: (r["date"] if r else None) for k, r in refs.items()}
    return out


def series(rows: list[dict], key: str, since: date):
    xs, ys = [], []
    for r in rows:
        if r["date"] < since.isoformat():
            continue
        v = metric(r, key)
        if v is not None:
            xs.append(date.fromisoformat(r["date"]))
            ys.append(v)
    return xs, ys
