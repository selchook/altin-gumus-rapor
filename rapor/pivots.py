"""Klasik (floor) pivot destek/direnç seviyeleri – günlük, haftalık, aylık.

  P  = (Y + D + K) / 3          Y: önceki dönemin en yükseği, D: en düşüğü, K: kapanışı
  R1 = 2P − D     S1 = 2P − Y
  R2 = P + (Y − D) S2 = P − (Y − D)
  R3 = Y + 2(P − D) S3 = D − 2(Y − P)

Günlük pivot bir önceki tamamlanmış işlem gününden, haftalık bir önceki haftadan,
aylık bir önceki takvim ayından hesaplanır.

Veri: günlük açılış/yüksek/düşük/kapanış (OHLC) çubukları. Sırayla Twelve Data
(TWELVEDATA_API_KEY tanımlıysa, spot), Yahoo Finance (vadeli fiyatlar spot fiyata göre
baz düzeltmesiyle) ve stooq.com (spot) denenir;
başarılı her indirme data/ohlc.csv dosyasına eklenir. İkisi de yanıt vermezse
kayıtlı veriler kullanılır. Gram TL çubukları ons çubuğu × o günün USD/TL
kapanışı ÷ 31,1035 ile türetilir.
"""
from __future__ import annotations

import csv
import io
import logging
import os
from datetime import date, timedelta

from . import OUNCE_GRAMS
from .providers import bar_date

log = logging.getLogger(__name__)

SYMS = {  # sembol: (Yahoo, stooq, Twelve Data)
    "xau": ("GC=F", "xauusd", "XAU/USD"),
    "xag": ("SI=F", "xagusd", "XAG/USD"),
    "usd": ("USDTRY=X", "usdtry", "USD/TRY"),
}
INSTRUMENTS = [  # anahtar, ad, birim, metal sembolü, TL'ye çevrilsin mi
    ("xau_usd", "Ons Altın", "$", "xau", False),
    ("gram_gold_try", "Gram Altın", "₺", "xau", True),
    ("xag_usd", "Ons Gümüş", "$", "xag", False),
    ("gram_silver_try", "Gram Gümüş", "₺", "xag", True),
]
LEVELS = ["R3", "R2", "R1", "P", "S1", "S2", "S3"]
PERIODS = [("g", "Günlük"), ("h", "Haftalık"), ("a", "Aylık")]
FIELDS = ["date", "sym", "open", "high", "low", "close", "source"]
KEEP_DAYS = 400


# ------------------------------------------------------------------ kaynaklar

def _valid(b) -> bool:
    try:
        o, h, l, c = (float(b[k]) for k in ("open", "high", "low", "close"))
    except (TypeError, ValueError, KeyError):
        return False
    # h > l: Yahoo verisinde zaman zaman görülen "yüksek = düşük" bozuk çubuklar elenir
    return 0 < l <= min(o, c) + 1e-9 and h >= max(o, c) - 1e-9 and h > l


def yahoo_bars(src, sym: str, spot: float | None) -> list[dict]:
    r = src.yahoo_chart(SYMS[sym][0], rng="3mo")
    q = r["indicators"]["quote"][0]
    adj = 1.0
    if sym in ("xau", "xag") and spot:
        last = r["meta"].get("regularMarketPrice")
        if last:
            adj = spot / float(last)  # vadeli -> spot baz düzeltmesi
    bars = []
    for i, ts in enumerate(r["timestamp"]):
        vals = [q.get(k, [None])[i] if i < len(q.get(k, [])) else None
                for k in ("open", "high", "low", "close")]
        if any(v is None for v in vals):
            continue
        d = bar_date(ts).isoformat()
        b = {"date": d, "sym": sym, "source": "yahoo",
             **{k: round(float(v) * adj, 4) for k, v in zip(("open", "high", "low", "close"), vals)}}
        if _valid(b):
            bars.append(b)
    if not bars:
        raise ValueError(f"yahoo {sym}: OHLC yok")
    return bars


def stooq_bars(src, sym: str, today: date) -> list[dict]:
    d1 = (today - timedelta(days=120)).strftime("%Y%m%d")
    url = f"https://stooq.com/q/d/l/?s={SYMS[sym][1]}&i=d&d1={d1}&d2={today:%Y%m%d}"
    text = src.get_text(url)
    rows = list(csv.DictReader(io.StringIO(text)))
    bars = []
    for r in rows:
        try:
            b = {"date": date.fromisoformat(r["Date"]).isoformat(), "sym": sym, "source": "stooq",
                 "open": float(r["Open"]), "high": float(r["High"]),
                 "low": float(r["Low"]), "close": float(r["Close"])}
        except (KeyError, ValueError, TypeError):
            continue
        if _valid(b):
            bars.append(b)
    if not bars:
        raise ValueError(f"stooq {sym}: veri yok ({text[:60]!r})")
    return bars


def twelvedata_bars(src, sym: str, api_key: str, symbol: str | None = None,
                    source: str = "twelvedata") -> list[dict]:
    """Twelve Data günlük OHLC (spot). Ücretsiz anahtar gerekir: twelvedata.com."""
    from urllib.parse import urlencode
    url = "https://api.twelvedata.com/time_series?" + urlencode(
        {"symbol": symbol or SYMS[sym][2], "interval": "1day", "outputsize": 120,
         "apikey": api_key})
    try:
        d = src.get_json(url)
    except Exception as e:
        # Hata mesajında API anahtarı görünmesin
        raise ValueError(f"twelvedata {sym}: {str(e).replace(api_key, '***')}") from None
    if not isinstance(d, dict) or d.get("status") != "ok":
        msg = str(d.get("message", "") if isinstance(d, dict) else d)[:160]
        raise ValueError(f"twelvedata {sym}: {msg.replace(api_key, '***')}")
    bars = []
    for v in d.get("values", []):
        try:
            b = {"date": date.fromisoformat(str(v["datetime"])[:10]).isoformat(), "sym": sym,
                 "source": source,
                 **{k: float(v[k]) for k in ("open", "high", "low", "close")}}
        except (KeyError, ValueError, TypeError):
            continue
        if _valid(b):
            bars.append(b)
    if not bars:
        raise ValueError(f"twelvedata {sym}: veri yok")
    return sorted(bars, key=lambda b: b["date"])


SLV_SOURCE = "twelvedata-slv"
SLV_NAME = "Twelve Data (gümüş: SLV fonu, yaklaşık)"


def slv_bars(src, api_key: str, spot: float | None, cached: list[dict], today: date) -> list[dict]:
    """Gümüş için SLV (iShares Silver Trust) çubuklarını gümüş ons fiyatına ölçekler.

    Twelve Data'nın ücretsiz planı XAG/USD vermez; SLV fonu ücretsizdir ve fiyatı gümüşü
    birebir izler (pay başına ≈0,9 ons). Ölçek, kayıttaki gerçek gümüş kapanışlarının
    aynı günlerdeki SLV kapanışlarına oranının medyanıdır (yavaş değişir). Kayıtta
    referans yoksa anlık spot ÷ son tamamlanmış SLV kapanışı kullanılır.
    SLV yalnızca New York seansında işlem gördüğünden yüksek/düşük aralığı 24 saatlik
    gümüş piyasasından biraz dar olabilir: seviyeler yaklaşıktır.
    """
    raw = twelvedata_bars(src, "xag", api_key, symbol="SLV", source=SLV_SOURCE)
    slv_close = {b["date"]: b["close"] for b in raw}
    ref = [b["close"] / slv_close[b["date"]] for b in
           sorted(cached, key=lambda b: b["date"])
           if b["sym"] == "xag" and b.get("source") != SLV_SOURCE and b["date"] in slv_close]
    if len(ref) >= 3:
        ref = sorted(ref[-10:])
        factor = ref[len(ref) // 2]
    else:
        done = [b for b in raw if b["date"] < today.isoformat()]
        if not spot or not done:
            raise ValueError("SLV ölçeği hesaplanamadı")
        factor = spot / done[-1]["close"]
    if not (0.5 < factor < 2.0):
        raise ValueError(f"SLV ölçeği mantıksız: {factor:.3f}")
    return [{**b, **{k: round(b[k] * factor, 4) for k in ("open", "high", "low", "close")}}
            for b in raw]


def fetch_bars(src, spot: dict, today: date, api_key: str = "",
               cached: list[dict] | None = None) -> tuple[list[dict], dict]:
    """Her sembol için sırayla Twelve Data (anahtar varsa), Yahoo ve stooq'u dener."""
    out, used = [], {}
    for sym in SYMS:
        sp = spot.get({"xau": "xau_usd", "xag": "xag_usd", "usd": "usd_try"}[sym])
        chain = [("Yahoo Finance", lambda: yahoo_bars(src, sym, sp)),
                 ("stooq", lambda: stooq_bars(src, sym, today))]
        if api_key:
            tds = [("Twelve Data", lambda: twelvedata_bars(src, sym, api_key))]
            if sym == "xag":  # ücretli planda XAG/USD, ücretsiz planda SLV ile yaklaşık
                tds.append((SLV_NAME, lambda: slv_bars(src, api_key, sp, cached or [], today)))
            chain = tds + chain
        for name, fn in chain:
            try:
                out += fn()
                used[sym] = name
                break
            except Exception as e:
                log.warning("pivot verisi %s / %s alınamadı: %s", sym, name, e)
    return out, used


# ---------------------------------------------------------------------- kayıt

def load(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    out = []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            try:
                b = {"date": r["date"], "sym": r["sym"], "source": r.get("source", ""),
                     **{k: float(r[k]) for k in ("open", "high", "low", "close")}}
            except (KeyError, ValueError):
                continue
            if _valid(b):
                out.append(b)
    return out


def merge(old: list[dict], new: list[dict], today: date) -> list[dict]:
    """Yeni çubuklar aynı (tarih, sembol) kaydının yerini alır; bugünün yarım çubuğu alınmaz."""
    t = today.isoformat()
    idx = {(b["date"], b["sym"]): b for b in old}
    for b in new:
        if b["date"] >= t:
            continue
        old_b = idx.get((b["date"], b["sym"]))
        # Gerçek gümüş verisi, SLV'den türetilmiş yaklaşık veriyle ezilmez
        if old_b and b.get("source") == SLV_SOURCE and old_b.get("source") != SLV_SOURCE:
            continue
        idx[(b["date"], b["sym"])] = b
    cutoff = (today - timedelta(days=KEEP_DAYS)).isoformat()
    return sorted((b for b in idx.values() if b["date"] >= cutoff),
                  key=lambda b: (b["date"], b["sym"]))


def save(path: str, bars: list[dict]) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for b in bars:
            w.writerow({k: b.get(k, "") for k in FIELDS})
    os.replace(tmp, path)


# ------------------------------------------------------------------- hesaplar

def classic(h: float, l: float, c: float) -> dict:
    p = (h + l + c) / 3
    return {"P": p, "R1": 2 * p - l, "S1": 2 * p - h, "R2": p + (h - l), "S2": p - (h - l),
            "R3": h + 2 * (p - l), "S3": l - 2 * (h - p)}


def _series(bars: list[dict], metal: str, to_try: bool) -> list[dict]:
    """Bir enstrümanın günlük (hafta içi) OHLC dizisi; gram TL için USD/TL ile çarpılır."""
    m = sorted((b for b in bars if b["sym"] == metal), key=lambda b: b["date"])
    if not to_try:
        return [b for b in m if date.fromisoformat(b["date"]).weekday() < 5]
    fx = sorted((b for b in bars if b["sym"] == "usd"), key=lambda b: b["date"])
    out, j, last_fx = [], 0, None
    for b in m:
        while j < len(fx) and fx[j]["date"] <= b["date"]:
            last_fx = fx[j]["close"]
            j += 1
        if last_fx is None or date.fromisoformat(b["date"]).weekday() >= 5:
            continue
        k = last_fx / OUNCE_GRAMS
        out.append({"date": b["date"], **{f: b[f] * k for f in ("open", "high", "low", "close")}})
    return out


def _period_bounds(today: date):
    """(günlük son tarih sınırı, önceki hafta [başlangıç, bitiş], önceki ay [başlangıç, bitiş])."""
    monday = today - timedelta(days=today.weekday())
    if today.weekday() >= 5:            # hafta sonu: biten hafta "önceki hafta" sayılır
        monday += timedelta(days=7)
    pw = (monday - timedelta(days=7), monday - timedelta(days=3))   # Pzt–Cuma
    first = today.replace(day=1)
    pm_end = first - timedelta(days=1)
    pm = (pm_end.replace(day=1), pm_end)
    return pw, pm


def _last_weekday(d: date) -> date:
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def _agg(bars):
    return {"high": max(b["high"] for b in bars), "low": min(b["low"] for b in bars),
            "close": bars[-1]["close"], "from": bars[0]["date"], "to": bars[-1]["date"]}


def compute(bars: list[dict], today: date, prices: dict, fresh: set | None = None) -> dict:
    """Her enstrüman ve dönem için pivot seviyeleri ve fiyatın konumu."""
    pw, pm = _period_bounds(today)
    t = today.isoformat()
    last_trading = today - timedelta(days=1)
    while last_trading.weekday() >= 5:
        last_trading -= timedelta(days=1)
    out = {}
    for key, name, unit, metal, to_try in INSTRUMENTS:
        s = [b for b in _series(bars, metal, to_try) if b["date"] < t]
        price = prices.get(key)
        res = {"name": name, "unit": unit, "price": price, "periods": {}}
        for pk, _ in PERIODS:
            ok_fresh = fresh is not None and metal in fresh and (not to_try or "usd" in fresh)
            if pk == "g":
                # Bugün taze indirilen veride son çubuk zaten son tamamlanmış gündür
                # (tatil olsa bile). Kayıttan geliyorsa son işlem gününe ait olmalı;
                # eskiyse yanlış (bayat) pivot göstermemek için boş bırakılır.
                recent = (today - timedelta(days=5)).isoformat()
                sel = [s[-1]] if s and ((ok_fresh and s[-1]["date"] >= recent)
                                        or s[-1]["date"] >= last_trading.isoformat()) else []
            else:
                lo, hi, need = (pw[0], pw[1], 3) if pk == "h" else (pm[0], pm[1], 12)
                sel = [b for b in s if lo.isoformat() <= b["date"] <= hi.isoformat()]
                # Dönemin kapanışı doğru olmalı: taze veride son çubuk gerçek kapanıştır
                # (tatiller dahil); yalnızca kayıttan geliyorsa dönemin son iş günü şart.
                complete = ok_fresh or (sel and sel[-1]["date"] >= _last_weekday(hi).isoformat())
                if len(sel) < need or not complete:
                    sel = []
            if not sel:
                res["periods"][pk] = None
                continue
            a = _agg(sel)
            lv = classic(a["high"], a["low"], a["close"])
            res["periods"][pk] = {"levels": lv, "basis": a, "position": position(price, lv)}
        out[key] = res
    return out


def position(price, lv) -> dict | None:
    """Fiyatın hangi iki seviye arasında olduğu."""
    if price is None:
        return None
    order = sorted(((v, k) for k, v in lv.items()), reverse=True)  # yüksekten düşüğe
    above = [k for v, k in order if v > price]
    below = [k for v, k in order if v <= price]
    res = above[-1] if above else None    # en yakın üstteki seviye (direnç)
    sup = below[0] if below else None     # en yakın alttaki seviye (destek)
    if res is None:
        text = f"{sup} üzerinde"
    elif sup is None:
        text = f"{res} altında"
    else:
        text = f"{sup} – {res} arası"
    return {"resistance": res, "support": sup, "text": text}


def build(src, cfg_path: str, today: date, spot: dict, prices: dict, save_cache: bool,
          api_key: str = ""):
    """Veriyi indirir/kayıttan okur, pivotları hesaplar. Ağ hatası raporu durdurmaz."""
    cached = load(cfg_path)
    if not api_key:
        log.warning("TWELVEDATA_API_KEY tanımlı değil; pivotlar için Yahoo/stooq/kayıtlı veri "
                    "deneniyor (README > Pivot verisi için API anahtarı).")
    new, used = fetch_bars(src, spot, today, api_key, cached)
    bars = merge(cached, new, today)
    if save_cache and new:
        try:
            save(cfg_path, bars)
        except Exception as e:
            log.warning("ohlc kaydı yazılamadı: %s", e)
    return {"table": compute(bars, today, prices, fresh=set(used)), "sources": used,
            "from_cache": [s for s in SYMS if s not in used], "has_key": bool(api_key)}
