"""Teknik analiz tabanlı al-sat sinyalleri, strateji önerileri ve geriye dönük test.

Her sinyal, yalnızca o güne kadarki kapanış verisiyle hesaplanır (geleceğe bakma
yoktur). Üç vade için ayrı gösterge setleri kullanılır:

  Günlük   (1-5 gün)   : RSI(14), Bollinger %B, MACD histogramı, EMA20, 5 günlük momentum
  Haftalık (1-4 hafta) : Fiyat/SMA50, SMA20-SMA50, MACD-sinyal, 20 günlük momentum, haftalık RSI
  Aylık    (1-3 ay)    : SMA50-SMA200 kesişimi, Fiyat/SMA200, 6 aylık momentum, aşırı uzama

Her gösterge -1 (satış) ile +1 (alış) arasında puan alır; ağırlıklı ortalama
-100..+100 skora çevrilir ve 7 kademeli etikete dönüştürülür.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from math import log, sqrt
from statistics import median, pstdev

HORIZONS = {  # anahtar: (ad, ileri test ufku - işlem günü)
    "g": ("Günlük", 5),
    "h": ("Haftalık", 20),
    "a": ("Aylık", 60),
}

LEVELS = [  # (etiket, kısa, renk-tonu)
    ("GÜÇLÜ AL", "Güçlü Al", "buy3"),
    ("ORTA AL", "Orta Al", "buy2"),
    ("ZAYIF AL", "Zayıf Al", "buy1"),
    ("NÖTR", "Nötr", "flat"),
    ("ZAYIF SAT", "Zayıf Sat", "sell1"),
    ("ORTA SAT", "Orta Sat", "sell2"),
    ("GÜÇLÜ SAT", "Güçlü Sat", "sell3"),
]
BUY_MIN, SELL_MAX = 10, -10   # bu eşiklerin dışı NÖTR


def label_for(score: float):
    """>=50 güçlü al, >=25 orta al, >=10 zayıf al, -10 < skor < 10 nötr,
    <=-10 zayıf sat, <=-25 orta sat, <=-50 güçlü sat."""
    if score >= 50:
        k = 0
    elif score >= 25:
        k = 1
    elif score >= BUY_MIN:
        k = 2
    elif score > SELL_MAX:
        k = 3
    elif score > -25:
        k = 4
    elif score > -50:
        k = 5
    else:
        k = 6
    return LEVELS[k]


def clamp(x, lo=-1.0, hi=1.0):
    return max(lo, min(hi, x))


def trnum(x, d=2):
    s = f"{x:,.{d}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def trpct(x, d=1, sign=True):
    sgn = "-" if x < 0 else ("+" if sign and x > 0 else "")
    return f"{sgn}%{trnum(abs(x), d)}"


# ---------------------------------------------------------------- göstergeler

def sma(xs, n):
    out, s = [None] * len(xs), 0.0
    for i, x in enumerate(xs):
        s += x
        if i >= n:
            s -= xs[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


def ema(xs, n):
    out, k, e = [None] * len(xs), 2 / (n + 1), None
    for i, x in enumerate(xs):
        if i == n - 1:
            e = sum(xs[:n]) / n
        elif i >= n:
            e = x * k + e * (1 - k)
        out[i] = e
    return out


def rsi(xs, n=14):
    """Wilder RSI."""
    out = [None] * len(xs)
    if len(xs) <= n:
        return out
    g = sum(max(xs[i] - xs[i - 1], 0) for i in range(1, n + 1)) / n
    lo = sum(max(xs[i - 1] - xs[i], 0) for i in range(1, n + 1)) / n
    out[n] = _rsi_val(g, lo)
    for i in range(n + 1, len(xs)):
        d = xs[i] - xs[i - 1]
        g = (g * (n - 1) + max(d, 0)) / n
        lo = (lo * (n - 1) + max(-d, 0)) / n
        out[i] = _rsi_val(g, lo)
    return out


def _rsi_val(g, lo):
    if g == 0 and lo == 0:
        return 50.0  # hiç hareket yok: nötr
    return 100.0 if lo == 0 else 100 - 100 / (1 + g / lo)


def _sign(x, tol):
    return 0 if abs(x) <= tol else (1 if x > 0 else -1)


def macd(xs, fast=12, slow=26, sig=9):
    ef, es = ema(xs, fast), ema(xs, slow)
    line = [(a - b) if a is not None and b is not None else None for a, b in zip(ef, es)]
    start = next((i for i, v in enumerate(line) if v is not None), len(xs))
    sig_part = ema([v for v in line[start:]], sig)
    signal = [None] * start + sig_part
    hist = [(a - b) if a is not None and b is not None else None for a, b in zip(line, signal)]
    return line, signal, hist


def rolling(xs, n, fn):
    return [fn(xs[i - n + 1:i + 1]) if i >= n - 1 else None for i in range(len(xs))]


@dataclass
class Factor:
    name: str
    score: float    # -1..+1
    weight: float
    text: str


@dataclass
class Signal:
    horizon: str
    score: float
    label: str
    short: str
    tone: str
    factors: list = field(default_factory=list)


class Analyzer:
    """Tek bir fiyat serisi (ör. gram altın TL) için tüm göstergeleri önceden hesaplar."""

    def __init__(self, closes: list[float], dates: list | None = None):
        c = self.c = list(closes)
        self.dates = dates or list(range(len(c)))
        self.n = len(c)
        self.sma20, self.sma50, self.sma200 = sma(c, 20), sma(c, 50), sma(c, 200)
        self.ema20 = ema(c, 20)
        self.rsi14 = rsi(c, 14)
        self.macd, self.macd_sig, self.macd_hist = macd(c)
        self.bb_sd = rolling(c, 20, pstdev)
        rets = [None] + [log(c[i] / c[i - 1]) for i in range(1, self.n)]
        self.vol20 = [pstdev(rets[i - 19:i + 1]) if i >= 20 else None for i in range(self.n)]
        self.hi20, self.lo20 = rolling(c, 20, max), rolling(c, 20, min)
        self.hi60, self.lo60 = rolling(c, 60, max), rolling(c, 60, min)
        self.hi252, self.lo252 = rolling(c, 252, max), rolling(c, 252, min)

    # ---------------------------------------------------------------- yardımcı
    def bb(self, i):
        m, s = self.sma20[i], self.bb_sd[i]
        if m is None or s is None:
            return None
        return m - 2 * s, m, m + 2 * s

    def vol(self, i):
        v = self.vol20[i]
        return v if v else 0.01

    def roc_z(self, i, k):
        """k günlük getiri, oynaklığa göre normalize (z-skor benzeri)."""
        if i < k:
            return None, None
        r = self.c[i] / self.c[i - k] - 1
        return r, r / (self.vol(i) * sqrt(k))

    def weekly_rsi(self, i):
        wk = self.c[i::-5][:40][::-1]  # her 5 işlem gününde bir kapanış
        if len(wk) < 16:
            return None
        return rsi(wk, 14)[-1]

    # -------------------------------------------------------------- faktörler
    def factors(self, i, hz) -> list[Factor] | None:
        p = self.c[i]
        tol = abs(p) * 1e-9
        F = []
        if hz == "g":
            r, bb, h = self.rsi14[i], self.bb(i), self.macd_hist[i]
            hp = self.macd_hist[i - 1] if i > 0 else None
            e, ep = self.ema20[i], self.ema20[i - 3] if i >= 3 else None
            ret5, z5 = self.roc_z(i, 5)
            if None in (r, bb, h, hp, e, ep, z5):
                return None
            # RSI (ortalamaya dönüş)
            if r < 30:
                s, t = 1, "aşırı satım bölgesi (tepki alımı olası)"
            elif r < 40:
                s, t = 0.5, "satım baskısı yüksek, aşırı satıma yakın"
            elif r > 70:
                s, t = -1, "aşırı alım bölgesi (düzeltme olası)"
            elif r > 60:
                s, t = -0.5, "alım bölgesinde, aşırı alıma yakın"
            else:
                s, t = 0, "nötr bölgede"
            F.append(Factor("RSI(14)", s, 1.0, f"RSI {trnum(r, 1)} – {t}"))
            lo, mid, up = bb
            pb = (p - lo) / (up - lo) if up > lo else 0.5
            if pb < 0:
                s, t = 1, "fiyat alt Bollinger bandının altında"
            elif pb < 0.2:
                s, t = 0.5, "fiyat alt banda yakın"
            elif pb > 1:
                s, t = -1, "fiyat üst Bollinger bandının üzerinde"
            elif pb > 0.8:
                s, t = -0.5, "fiyat üst banda yakın"
            else:
                s, t = 0, "fiyat bantların ortasında"
            F.append(Factor("Bollinger", s, 1.0, f"{t} (%B {trnum(pb * 100, 0)})"))
            sh, sd = _sign(h, tol), _sign(h - hp, tol)
            if sh > 0:
                s, t = (1, "pozitif ve güçleniyor") if sd > 0 else (0.3, "pozitif ama zayıflıyor")
            elif sh < 0:
                s, t = (-1, "negatif ve derinleşiyor") if sd < 0 else (-0.3, "negatif ama toparlanıyor")
            else:
                s, t = 0, "sıfır civarında (yön yok)"
            F.append(Factor("MACD", s, 1.5, f"MACD histogramı {t}"))
            se, sp = _sign(e - ep, tol), _sign(p - e, tol)
            trend = {1: "ortalama yükseliyor", -1: "ortalama düşüyor", 0: "ortalama yatay"}[se]
            if sp > 0:
                s, t = (1 if se > 0 else 0.3), f"üzerinde, {trend}"
            elif sp < 0:
                s, t = (-1 if se < 0 else -0.3), f"altında, {trend}"
            else:
                s, t = 0, f"üzerinde/çok yakınında, {trend}"
            F.append(Factor("EMA20", s, 1.5, f"Fiyat 20 günlük üssel ortalamanın {t}"))
            F.append(Factor("Momentum (5g)", clamp(z5 / 2), 1.0,
                            f"Son 5 işlem günü getirisi {trpct(ret5 * 100)}"))
        elif hz == "h":
            m20, m50 = self.sma20[i], self.sma50[i]
            ml, ms = self.macd[i], self.macd_sig[i]
            ret20, z20 = self.roc_z(i, 20)
            wr = self.weekly_rsi(i)
            if None in (m20, m50, ml, ms, z20, wr):
                return None
            d50 = p / m50 - 1
            F.append(Factor("Fiyat/SMA50", clamp(d50 / 0.05), 1.5,
                            f"Fiyat 50 günlük ortalamanın {trpct(abs(d50) * 100, sign=False)} "
                            f"{'üzerinde' if d50 >= 0 else 'altında'}"))
            gap = m20 / m50 - 1
            sg_ = _sign(gap, 1e-9)
            s = sg_ * (0.5 if abs(gap) < 0.005 else 1)
            F.append(Factor("SMA20/SMA50", s, 1.0, {
                1: "20 günlük ortalama 50 günlüğün üzerinde (orta vadeli yükseliş)",
                -1: "20 günlük ortalama 50 günlüğün altında (orta vadeli düşüş)",
                0: "20 ve 50 günlük ortalamalar eşit (yön yok)"}[sg_]))
            a, b = _sign(ml - ms, tol), _sign(ml, tol)
            pos = {1: "üzerinde", -1: "altında", 0: "üzerinde/eşit"}
            F.append(Factor("MACD", 0.5 * a + 0.5 * b, 1.5,
                            f"MACD sinyal çizgisinin {pos[a]}, sıfırın {pos[b]}"))
            F.append(Factor("Momentum (20g)", clamp(z20 / 2), 1.0,
                            f"Son 20 işlem günü getirisi {trpct(ret20 * 100)}"))
            # 50 üstü güç, altı zayıflık; uç bölgelerde (aşırı alım/satım) puan
            # kademeli olarak sıfıra iner (dönüş riski), ani sıçrama yoktur.
            if wr > 70:
                s, t = max(0.0, 1 - (wr - 70) / 10), "aşırı alım bölgesi (yükseliş yorulabilir)"
            elif wr < 30:
                s, t = min(0.0, -1 + (30 - wr) / 10), "aşırı satım bölgesi (düşüş yorulabilir)"
            else:
                s = clamp((wr - 50) / 20)
                t = "güçlü bölge" if wr >= 55 else "zayıf bölge" if wr <= 45 else "nötr"
            F.append(Factor("Haftalık RSI", s, 1.0, f"Haftalık RSI {trnum(wr, 1)} – {t}"))
        else:  # aylık
            m50, m200 = self.sma50[i], self.sma200[i]
            ret126, z126 = self.roc_z(i, 126)
            if None in (m50, m200, z126):
                return None
            gap = m50 / m200 - 1
            s = _sign(gap, 1e-9) * (0.5 if abs(gap) < 0.01 else 1)
            F.append(Factor("SMA50/SMA200", s, 1.5,
                            "Altın kesişim bölgesi: 50 günlük ortalama 200 günlüğün üzerinde"
                            if gap > 0 else
                            "Ölüm kesişimi bölgesi: 50 günlük ortalama 200 günlüğün altında"))
            d200 = p / m200 - 1
            F.append(Factor("Fiyat/SMA200", clamp(d200 / 0.10), 1.5,
                            f"Fiyat 200 günlük ortalamanın {trpct(abs(d200) * 100, sign=False)} "
                            f"{'üzerinde' if d200 >= 0 else 'altında'}"))
            F.append(Factor("Momentum (6 ay)", clamp(z126 / 1.5), 1.5,
                            f"Son 6 ay getirisi {trpct(ret126 * 100)}"))
            if d200 > 0.30:
                s, t = -1, "fiyat uzun vadeli ortalamadan çok uzaklaştı (sert düzeltme riski)"
            elif d200 > 0.20:
                s, t = -0.5, "fiyat uzun vadeli ortalamadan belirgin uzaklaştı"
            elif d200 < -0.20:
                s, t = 0.5, "fiyat uzun vadeli ortalamanın çok altında (tepki potansiyeli)"
            else:
                s, t = 0, "uzun vadeli ortalamaya göre aşırı uzama yok"
            F.append(Factor("Aşırı uzama", s, 1.0, t[0].upper() + t[1:]))
        return F

    def signal(self, i, hz) -> Signal | None:
        if i < 0 or i >= self.n:
            return None
        F = self.factors(i, hz)
        if not F:
            return None
        score = 100 * sum(f.score * f.weight for f in F) / sum(f.weight for f in F)
        lab, short, tone = label_for(score)
        return Signal(hz, score, lab, short, tone, F)

    # --------------------------------------------------------------- strateji
    def plan(self, i, sig: Signal) -> dict:
        """Destek/direnç, zarar-kes, hedef ve öneri metni."""
        p, hz = self.c[i], sig.horizon
        h = HORIZONS[hz][1]
        cap = {"g": 0.04, "h": 0.08, "a": 0.12}[hz]          # vadeye göre azami salınım
        band = max(min(p * self.vol(i) * sqrt(h) * 1.5, p * cap), p * 0.003)
        bb = self.bb(i) or (None, None, None)
        cand = {
            "g": ([bb[0], self.lo20[i], self.ema20[i]], [bb[2], self.hi20[i], self.ema20[i]]),
            "h": ([self.sma50[i], self.sma20[i], self.lo60[i]], [self.sma20[i], self.sma50[i], self.hi60[i]]),
            "a": ([self.sma200[i], self.sma50[i], self.lo252[i]], [self.sma50[i], self.sma200[i], self.hi252[i]]),
        }[hz]
        # Destek en fazla 1,25 bant aşağıda aranır; zarar-kes her zaman desteğin altında
        # kalır (en fazla 1,5 bant). Hedef: varsa en yakın direnç, yoksa 2 bant yukarısı.
        below = [x for x in cand[0] if x is not None and p - 1.25 * band <= x < p * 0.998]
        above = [x for x in cand[1] if x is not None and p * 1.002 < x <= p + 2 * band]
        support = max(below) if below else p - band
        resist = min(above) if above else p + band
        stop = min(support - 0.25 * band, p - 0.5 * band)
        risk = p - stop
        target = resist if above else min(p + 2 * risk, p + 2 * band)

        s = sig.score
        if s >= 50:
            act = ("Alım için güçlü görünüm. Kademeli alım önerilir: yarısı şimdi, kalanı "
                   "destek seviyesine geri çekilmelerde.")
        elif s >= 25:
            act = ("Alım yönlü görünüm. Üç parçalı kademeli alım: 1/3 şimdi, 1/3 destek "
                   "civarında, 1/3 direnç üzerinde kalıcılık sağlanırsa.")
        elif s >= BUY_MIN:
            act = ("Hafif pozitif. Mevcut pozisyon korunabilir; yeni alım için destek "
                   "seviyesine geri çekilme beklemek daha uygun.")
        elif s > SELL_MAX:
            act = ("Belirgin yön yok: BEKLE. Direnç üzerinde kapanış alım, destek altında "
                   "kapanış satış sinyalini güçlendirir.")
        elif s > -25:
            act = ("Hafif negatif. Yeni alımda acele etmeyin; elinizde varsa destek "
                   "seviyesinin altına inilip inilmediğini takip edin.")
        elif s > -50:
            act = ("Satış yönlü görünüm. Pozisyonun bir kısmı (1/3) azaltılabilir veya "
                   "direnç yakınında kâr alınabilir; yeni alım için yeniden alım bölgesi beklenebilir.")
        else:
            act = ("Güçlü düşüş eğilimi. Yeni alımı erteleyin; pozisyonu azaltma / korunma "
                   "öncelikli. Trend dönüş seviyesi aşılmadan dip avcılığı riskli.")
        return {"action": act, "price": p, "support": support, "resistance": resist,
                "stop": stop, "target": target,
                "buy_side": s >= BUY_MIN, "sell_side": s <= SELL_MAX}

    # ------------------------------------------------------- geriye dönük test
    def backtest(self, hz) -> dict:
        """Her gün için sinyali hesaplar, `h` gün sonraki getiriyle karşılaştırır."""
        h = HORIZONS[hz][1]
        all_r, buy, sell, evaluated = [], [], [], []
        for i in range(self.n - h):
            sig = self.signal(i, hz)
            if sig is None:
                continue
            r = self.c[i + h] / self.c[i] - 1
            all_r.append(r)
            evaluated.append(i)
            if sig.score >= BUY_MIN:
                buy.append((i, r))
            elif sig.score <= SELL_MAX:
                sell.append((i, r))

        def stats(items, want_up):
            if not items:
                return None
            rs = [r for _, r in items]
            idx = [i for i, _ in items]
            # Bağımsız örnek: birbiriyle örtüşmeyen (en az h gün arayla) pencere sayısı
            eff, last = 0, -10 ** 9
            for i in idx:
                if i - last >= h:
                    eff, last = eff + 1, i
            runs = sum(1 for k, i in enumerate(idx) if k == 0 or idx[k - 1] != i - 1)
            hits = sum(1 for r in rs if (r > 0) == want_up)
            return {"n": len(rs), "eff_n": eff, "runs": runs, "hit": 100 * hits / len(rs),
                    "avg": 100 * sum(rs) / len(rs), "med": 100 * median(rs)}

        if not all_r:
            return {"horizon": hz, "days": h, "n": 0}
        base_up = 100 * sum(1 for r in all_r if r > 0) / len(all_r)
        return {
            "horizon": hz, "days": h, "n": len(all_r),
            "base_up": base_up, "base_avg": 100 * sum(all_r) / len(all_r),
            "buy": stats(buy, True), "sell": stats(sell, False),
            "start": self.dates[evaluated[0]], "end": self.dates[evaluated[-1]],
        }


# --------------------------------------------------------- portföy dağılımı

def ratio_view(ratios: list[float]) -> dict | None:
    """Altın/gümüş rasyosunun son 1 yıla göre konumu -> görece değer yorumu."""
    if len(ratios) < 120:
        return None
    win = ratios[-252:]
    m, sd = sum(win) / len(win), pstdev(win)
    cur = ratios[-1]
    z = (cur - m) / sd if sd else 0.0
    if z > 1:
        text = ("Rasyo son 1 yıl ortalamasının belirgin üzerinde: gümüş altına göre görece "
                "ucuz. Yeni alımlarda gümüş ağırlığını bir miktar artırmak düşünülebilir.")
    elif z < -1:
        text = ("Rasyo son 1 yıl ortalamasının belirgin altında: altın gümüşe göre görece "
                "ucuz. Yeni alımlarda altın ağırlığını bir miktar artırmak düşünülebilir.")
    else:
        text = "Rasyo olağan aralıkta: altın/gümüş dağılımında değişiklik için güçlü bir neden yok."
    return {"ratio": cur, "mean": m, "z": z, "text": text}


def vol_regime(an: Analyzer, i: int) -> dict | None:
    vols = [v for v in an.vol20[max(0, i - 252):i + 1] if v]
    if len(vols) < 60 or not an.vol20[i]:
        return None
    cur, med = an.vol20[i], median(vols)
    ann = cur * sqrt(252) * 100
    if cur > med * 1.4:
        txt = "Oynaklık yüksek: pozisyon büyüklüğünü küçük tutun, zarar-kes seviyelerine sadık kalın."
    elif cur < med * 0.75:
        txt = "Oynaklık düşük: sakin piyasa; sert kırılımlar öncesi sıkışma olabilir."
    else:
        txt = "Oynaklık normal seviyede."
    return {"annual": ann, "ratio": cur / med, "text": txt}


# ----------------------------------------------------------------- tam analiz

SERIES = [  # anahtar, metal, baz, birim
    ("gram_gold_try", "Altın", "Gram ₺", "₺"),
    ("xau_usd", "Altın", "Ons $", "$"),
    ("gram_silver_try", "Gümüş", "Gram ₺", "₺"),
    ("xag_usd", "Gümüş", "Ons $", "$"),
]
MIN_POINTS = 40


def _weekday_series(rows, key, metric_fn):
    from datetime import date as _d
    pts = []
    for r in rows:
        if _d.fromisoformat(r["date"]).weekday() >= 5:  # hafta sonu kayıtları tekrar sayılmasın
            continue
        v = metric_fn(r, key)
        if v:
            pts.append((r["date"], v))
    return pts


def reliability(bt: dict, sig: Signal) -> dict | None:
    """Sinyalin yönüne göre geçmiş isabet oranı ve taban (rastgele) oran."""
    if not bt or not bt.get("n") or sig is None:
        return None
    if sig.score >= BUY_MIN:
        st, base = bt.get("buy"), bt["base_up"]
    elif sig.score <= SELL_MAX:
        st, base = bt.get("sell"), 100 - bt["base_up"]
    else:
        return None
    if not st:
        return {"none": True}  # bu yönde geçmişte hiç sinyal oluşmadı
    return {"hit": st["hit"], "base": base, "n": st["n"], "eff_n": st["eff_n"],
            "runs": st["runs"], "avg": st["avg"], "base_avg": bt["base_avg"],
            "low_conf": st["eff_n"] < 30, "edge": st["hit"] - base}


def analyze(rows: list[dict], metric_fn, today: str | None = None) -> dict:
    """`today` verilirse, son veri günü bugün değilse (hafta sonu) sinyal
    değişikliği bildirilmez; aksi hâlde Cuma'nın değişiklikleri tekrarlanırdı."""
    out = {"series": {}, "changes": [], "ratio": None, "fx": None}
    for key, metal, base, unit in SERIES:
        pts = _weekday_series(rows, key, metric_fn)
        if len(pts) < MIN_POINTS:
            out["series"][key] = None
            continue
        an = Analyzer([v for _, v in pts], [d for d, _ in pts])
        i = an.n - 1
        e = {"key": key, "metal": metal, "base": base, "unit": unit, "date": pts[-1][0],
             "price": an.c[i], "signals": {}, "plans": {}, "backtest": {}, "rel": {},
             "vol": vol_regime(an, i)}
        for hz in HORIZONS:
            sig, prev = an.signal(i, hz), an.signal(i - 1, hz)
            e["signals"][hz] = sig
            e["backtest"][hz] = an.backtest(hz)
            if sig:
                e["plans"][hz] = an.plan(i, sig)
                e["rel"][hz] = reliability(e["backtest"][hz], sig)
            fresh = today is None or pts[-1][0] == today
            # küçük oynamalarla eşik etrafında gidip gelmeyi bildirme (en az 5 puan)
            if fresh and sig and prev and sig.label != prev.label and abs(sig.score - prev.score) >= 5:
                out["changes"].append(
                    f"{metal} ({base}) {HORIZONS[hz][0].lower()}: {prev.short} → {sig.short}")
        out["series"][key] = e

    ratio_pts = _weekday_series(
        rows, "gold_silver_ratio", metric_fn)
    out["ratio"] = ratio_view([v for _, v in ratio_pts])

    fx = _weekday_series(rows, "usd_try", metric_fn)
    if len(fx) > 60:
        c = [v for _, v in fx]
        m20, m60 = (c[-1] / c[-21] - 1) * 100, (c[-1] / c[-61] - 1) * 100
        if m60 > 1:
            tail = ("TL'deki değer kaybı gram fiyatlarını ons fiyatından bağımsız olarak "
                    "destekliyor; TL bazlı SAT sinyallerini ons bazlılarla birlikte değerlendirin.")
        elif m60 < -1:
            tail = ("TL değer kazanıyor; bu, gram fiyatlarını ons fiyatından bağımsız olarak "
                    "aşağı çekiyor.")
        else:
            tail = "Kur son aylarda yatay; gram fiyatları büyük ölçüde ons fiyatını izliyor."
        out["fx"] = {"m1": m20, "m3": m60,
                     "text": f"USD/TL son 1 ayda {trpct(m20)}, son 3 ayda {trpct(m60)} değişti. {tail}"}
    return out
