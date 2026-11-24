"""Fiyat kaynakları.

Her büyüklük için birden fazla ücretsiz (API anahtarı gerektirmeyen) kaynak
sırayla denenir; ilk geçerli ve makul aralıktaki değer kullanılır.

  Ons altın / gümüş (USD) : gold-api.com  ->  Yahoo Finance (vadeli)  -> Truncgil
  USD/TRY, EUR/TRY        : Yahoo Finance ->  Truncgil  ->  open.er-api.com
  Kuyumcu fiyatları (TRY) : Truncgil (gram, çeyrek, yarım, tam, ... alış/satış)
"""
from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from . import OUNCE_GRAMS

log = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

# Mantıksız değerleri (bozuk API cevabı vb.) elemek için geniş sınırlar.
SANITY = {
    "xau_usd": (300.0, 50_000.0),
    "xag_usd": (3.0, 1_000.0),
    "usd_try": (1.0, 1_000.0),
    "eur_try": (1.0, 1_000.0),
}

YAHOO_SYMBOLS = {
    "xau_usd": "GC=F",
    "xag_usd": "SI=F",
    "usd_try": "USDTRY=X",
    "eur_try": "EURTRY=X",
}

# Truncgil v4 anahtarları -> rapordaki ad
TR_MARKET_ITEMS = [
    ("GRA", "Gram Altın (24 ayar)"),
    ("HAS", "Has Altın (gram)"),
    ("YIA", "22 Ayar Bilezik (gram)"),
    ("18AYARALTIN", "18 Ayar (gram)"),
    ("14AYARALTIN", "14 Ayar (gram)"),
    ("CEYREKALTIN", "Çeyrek Altın"),
    ("YARIMALTIN", "Yarım Altın"),
    ("TAMALTIN", "Tam Altın"),
    ("CUMHURIYETALTINI", "Cumhuriyet Altını"),
    ("ATAALTIN", "Ata Altın"),
    ("RESATALTIN", "Reşat Altın"),
    ("GREMSEALTIN", "Gremse Altın"),
    ("IKIBUCUKALTIN", "İkibuçuk Altın"),
    ("BESLIALTIN", "Beşli Altın"),
    ("GUMUS", "Gram Gümüş"),
]


class FetchError(Exception):
    pass


def http_get_json(url: str, *, retries: int = 3, timeout: float = 20.0) -> dict:
    """URL'den JSON çeker; geçici hatalarda üstel bekleme ile tekrar dener."""
    last: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            last = e
            # 4xx (429 hariç) kalıcıdır, tekrar denemeye gerek yok
            if 400 <= e.code < 500 and e.code != 429:
                break
        except Exception as e:  # ağ hatası, zaman aşımı, bozuk JSON
            last = e
        if attempt < retries:
            time.sleep(2 ** attempt)
    raise FetchError(f"{url}: {last}")


def http_get_text(url: str, *, retries: int = 2, timeout: float = 20.0) -> str:
    last: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except Exception as e:
            last = e
            if attempt < retries:
                time.sleep(2 * attempt)
    raise FetchError(f"{url}: {last}")


def _check(key: str, value) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise FetchError(f"{key}: sayı değil ({value!r})")
    lo, hi = SANITY[key]
    if not (lo <= v <= hi):
        raise FetchError(f"{key}: makul aralık dışında ({v})")
    return v


# ---------------------------------------------------------------- kaynaklar

class Sources:
    """Tüm ağ erişimi bu sınıftan geçer (testlerde sahte sürümü kullanılır)."""

    def __init__(self, get_json=http_get_json, get_text=None):
        self.get_json = get_json
        # metin indirici çağrı anında çözülür (testlerde modül düzeyinde değiştirilebilir)
        self.get_text = get_text or (lambda url, **kw: http_get_text(url, **kw))
        self._truncgil: dict | None = None
        self._truncgil_err: Exception | None = None

    # --- Truncgil (tek istekte her şey, önbelleğe alınır)
    def truncgil(self) -> dict:
        if self._truncgil is None and self._truncgil_err is None:
            try:
                d = self.get_json("https://finans.truncgil.com/v4/today.json")
                if not isinstance(d, dict) or "GRA" not in d:
                    raise FetchError("truncgil: beklenmeyen yapı")
                self._truncgil = d
            except Exception as e:
                self._truncgil_err = e
        if self._truncgil is None:
            raise FetchError(f"truncgil: {self._truncgil_err}")
        return self._truncgil

    # --- tekil kaynaklar
    def gold_api(self, key: str) -> float:
        sym = {"xau_usd": "XAU", "xag_usd": "XAG"}[key]
        d = self.get_json(f"https://api.gold-api.com/price/{sym}")
        return _check(key, d.get("price"))

    def yahoo_chart(self, symbol: str, rng: str = "5d") -> dict:
        last: Exception | None = None
        for host in ("query2", "query1"):
            url = (
                f"https://{host}.finance.yahoo.com/v8/finance/chart/"
                f"{urllib.request.quote(symbol)}?range={rng}&interval=1d"
            )
            try:
                d = self.get_json(url)
                return d["chart"]["result"][0]
            except Exception as e:
                last = e
        raise FetchError(f"yahoo {symbol}: {last}")

    def yahoo(self, key: str) -> float:
        r = self.yahoo_chart(YAHOO_SYMBOLS[key])
        return _check(key, r["meta"]["regularMarketPrice"])

    def truncgil_fx(self, key: str) -> float:
        d = self.truncgil()
        code = {"usd_try": "USD", "eur_try": "EUR"}[key]
        e = d[code]
        mid = (float(e["Buying"]) + float(e["Selling"])) / 2
        return _check(key, mid)

    def truncgil_ounce(self, key: str) -> float:
        """Truncgil gram TRY fiyatından onsa (USD) geri hesap."""
        d = self.truncgil()
        item = d["GRA"] if key == "xau_usd" else d["GUMUS"]
        usd = self.truncgil_fx("usd_try")
        gram_try = (float(item["Buying"]) + float(item["Selling"])) / 2
        return _check(key, gram_try * OUNCE_GRAMS / usd)

    def er_api(self, key: str) -> float:
        d = self.get_json("https://open.er-api.com/v6/latest/USD")
        rates = d["rates"]
        if key == "usd_try":
            return _check(key, rates["TRY"])
        return _check(key, float(rates["TRY"]) / float(rates["EUR"]))

    # --- sıralı deneme
    def chain(self, key: str) -> list:
        if key in ("xau_usd", "xag_usd"):
            return [
                ("gold-api.com", lambda: self.gold_api(key)),
                ("Yahoo Finance", lambda: self.yahoo(key)),
                ("Truncgil", lambda: self.truncgil_ounce(key)),
            ]
        return [
            ("Yahoo Finance", lambda: self.yahoo(key)),
            ("Truncgil", lambda: self.truncgil_fx(key)),
            ("open.er-api.com", lambda: self.er_api(key)),
        ]


@dataclass
class Snapshot:
    values: dict = field(default_factory=dict)    # key -> float | None
    sources: dict = field(default_factory=dict)   # key -> kaynak adı
    errors: list = field(default_factory=list)    # okunabilir hata mesajları
    market: list = field(default_factory=list)    # kuyumcu fiyatları
    market_time: str | None = None


def fetch_snapshot(src: Sources) -> Snapshot:
    snap = Snapshot()
    for key in ("xau_usd", "xag_usd", "usd_try", "eur_try"):
        snap.values[key] = None
        for name, fn in src.chain(key):
            try:
                snap.values[key] = fn()
                snap.sources[key] = name
                break
            except Exception as e:
                log.warning("%s / %s başarısız: %s", key, name, e)
                snap.errors.append(f"{key} ({name}): {e}")
    snap.market, snap.market_time = fetch_market(src, snap)
    return snap


def fetch_market(src: Sources, snap: Snapshot):
    """Kuyumcu (Kapalıçarşı) alış/satış fiyatları. Hata olursa boş döner."""
    try:
        d = src.truncgil()
    except Exception as e:
        log.warning("kuyumcu fiyatları alınamadı: %s", e)
        return [], None

    # Tutarlılık kontrolü: kuyumcu gram altını teorik değerden çok sapıyorsa
    # (ör. API bozuk/eski veri) bu bölümü hiç göstermeyiz.
    xau, usd = snap.values.get("xau_usd"), snap.values.get("usd_try")
    try:
        gra = (float(d["GRA"]["Buying"]) + float(d["GRA"]["Selling"])) / 2
        if xau and usd:
            theo = xau * usd / OUNCE_GRAMS
            if abs(gra / theo - 1) > 0.08:
                log.warning("kuyumcu gram altın (%s) teorikten (%s) çok farklı", gra, theo)
                return [], None
    except Exception as e:
        log.warning("kuyumcu verisi okunamadı: %s", e)
        return [], None

    rows = []
    for code, label in TR_MARKET_ITEMS:
        e = d.get(code)
        if not isinstance(e, dict):
            continue
        try:
            buy = float(e.get("Buying") or 0)
            sell = float(e.get("Selling") or 0)
            chg = e.get("Change")
            chg = float(chg) if chg is not None else None
        except (TypeError, ValueError):
            continue
        if buy <= 0 and sell <= 0:
            continue
        rows.append({"code": code, "name": label, "buy": buy or None,
                     "sell": sell or None, "change": chg})
    return rows, d.get("Update_Date")


# ---------------------------------------------------------- geçmiş (ilk kurulum)

def bar_date(ts: int) -> date:
    """Yahoo günlük çubuğunun işlem tarihi.

    Yahoo günlük çubukları borsanın yerel gece yarısında zaman damgalar (ör. New York
    için yazın 04:00, kışın 05:00 UTC; Londra için yazın önceki gün 23:00 UTC).
    `meta.gmtoffset` yalnızca *şu anki* farkı verdiğinden yaz saatinde tarihleri bir gün
    kaydırır. UTC-12..+12 arasındaki her yerel gece yarısına 12 saat eklemek, kış/yaz
    saatinden bağımsız olarak doğru takvim gününü verir.
    """
    return datetime.fromtimestamp(ts + 12 * 3600, tz=timezone.utc).date()


def _yahoo_daily(src: Sources, key: str) -> dict:
    r = src.yahoo_chart(YAHOO_SYMBOLS[key], rng="5y")
    out = {}
    for ts, close in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]):
        if close is None:
            continue
        d = bar_date(ts)
        out[d] = float(close)
    return out


def fetch_backfill(src: Sources, today_values: dict, until: date) -> list[dict]:
    """Son 5 yılın günlük kapanışlarını Yahoo'dan çeker (yalnız ilk çalıştırmada).

    Yahoo metal fiyatları vadeli kontrat (GC=F/SI=F) olduğundan, spot fiyat ile
    aradaki fark (baz) bugünkü orana göre düzeltilir; böylece ilk raporda
    günlük/haftalık değişimler yapay olarak sapmaz.
    """
    series = {k: _yahoo_daily(src, k) for k in ("xau_usd", "xag_usd", "usd_try")}
    try:
        series["eur_try"] = _yahoo_daily(src, "eur_try")
    except Exception as e:
        log.warning("EUR/TRY geçmişi alınamadı: %s", e)
        series["eur_try"] = {}

    adj = {}
    for k in ("xau_usd", "xag_usd"):
        s = series[k]
        last = s[max(s)] if s else None
        adj[k] = (today_values[k] / last) if (last and today_values.get(k)) else 1.0

    rows, last_fx = [], {}
    all_days = sorted(set(series["xau_usd"]) | set(series["usd_try"]))
    for d in all_days:
        if d >= until:
            continue
        for k in ("usd_try", "eur_try"):  # kur tatilde yoksa son değeri taşı
            if d in series[k]:
                last_fx[k] = series[k][d]
        xau, xag = series["xau_usd"].get(d), series["xag_usd"].get(d)
        if xau is None or xag is None or "usd_try" not in last_fx:
            continue
        rows.append({
            "date": d.isoformat(),
            "xau_usd": round(xau * adj["xau_usd"], 4),
            "xag_usd": round(xag * adj["xag_usd"], 4),
            "usd_try": round(last_fx["usd_try"], 4),
            "eur_try": round(last_fx["eur_try"], 4) if "eur_try" in last_fx else None,
            "source": "yahoo-backfill",
        })
    return rows
