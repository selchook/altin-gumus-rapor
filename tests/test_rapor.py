"""Testler: python -m unittest discover -s tests -v

Ağ erişimi gerektirmez; tests/fixtures altındaki gerçek API cevapları kullanılır.
"""
import json
import os
import smtplib
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rapor import OUNCE_GRAMS, history, mailer, render  # noqa: E402
from rapor import __main__ as app  # noqa: E402
from rapor import signals as sg  # noqa: E402
from rapor.providers import (FetchError, Sources, fetch_backfill,  # noqa: E402
                             fetch_snapshot)

import logging  # noqa: E402
logging.disable(logging.CRITICAL)

FX = os.path.join(os.path.dirname(__file__), "fixtures")
TR = timezone(timedelta(hours=3))


def fixture(name):
    with open(os.path.join(FX, name), encoding="utf-8") as f:
        return json.load(f)


ROUTES = {
    "gold-api.com/price/XAU": "gold_api_xau.json",
    "gold-api.com/price/XAG": "gold_api_xag.json",
    "truncgil.com": "truncgil_v4.json",
    "open.er-api.com": "er_api.json",
    "GC%3DF": "yahoo_gc.json",
    "SI%3DF": "yahoo_si.json",
    "USDTRY%3DX": "yahoo_usdtry.json",
    "EURTRY%3DX": "yahoo_eurtry.json",
    "XAU%2FUSD": "td_xau.json",
    "XAG%2FUSD": "td_xag.json",
    "USD%2FTRY": "td_usd.json",
}


def fake_get_json(fail=()):
    """URL'ye göre fixture döndürür; `fail` içindeki parçaları içeren URL'ler hata verir."""
    calls = []

    def get(url, **_):
        calls.append(url)
        for part in fail:
            if part in url:
                raise FetchError(f"sahte hata: {url}")
        for part, name in ROUTES.items():
            if part in url:
                return fixture(name)
        raise FetchError(f"route yok: {url}")
    get.calls = calls
    return get


STOOQ = {"s=xauusd": "stooq_xauusd.csv", "s=xagusd": "stooq_xagusd.csv",
         "s=usdtry": "stooq_usdtry.csv"}


def fake_get_text(fail=()):
    def get(url, **_):
        for part in fail:
            if part in url:
                raise FetchError(f"sahte hata: {url}")
        for part, name in STOOQ.items():
            if part in url:
                with open(os.path.join(FX, name), encoding="utf-8") as f:
                    return f.read()
        raise FetchError(f"route yok: {url}")
    return get


# Testler hiçbir zaman gerçek ağa çıkmasın: varsayılan metin indiricisi sahte
import rapor.providers as _prov  # noqa: E402
_prov.http_get_text = fake_get_text()

XAU = fixture("gold_api_xau.json")["price"]
XAG = fixture("gold_api_xag.json")["price"]


# ------------------------------------------------------------------ biçim

class TestFormat(unittest.TestCase):
    def test_num(self):
        self.assertEqual(render.num(1234567.891), "1.234.567,89")
        self.assertEqual(render.num(0.5, 4), "0,5000")
        self.assertEqual(render.num(None), "—")

    def test_pct(self):
        self.assertEqual(render.pct(1.234), "▲ %1,23")
        self.assertEqual(render.pct(-0.5), "▼ %0,50")
        self.assertEqual(render.pct(0.001), "%0,00")
        self.assertEqual(render.pct(None), "—")

    def test_money(self):
        self.assertEqual(render.money(3564.35, "$"), "$3.564,35")
        self.assertEqual(render.money(5800, "₺", 0), "5.800 ₺")
        self.assertEqual(render.money(104.2, "€"), "104,20 €")

    def test_date(self):
        self.assertEqual(render.tr_date(datetime(2026, 11, 24)), "24 Kasım 2026, Salı")


# -------------------------------------------------------------- kaynaklar

class TestProviders(unittest.TestCase):
    def test_primary_sources(self):
        snap = fetch_snapshot(Sources(fake_get_json(fail=["yahoo"])))
        self.assertAlmostEqual(snap.values["xau_usd"], XAU)
        self.assertAlmostEqual(snap.values["xag_usd"], XAG)
        self.assertEqual(snap.sources["xau_usd"], "gold-api.com")
        self.assertEqual(snap.sources["usd_try"], "Truncgil")
        self.assertTrue(40 < snap.values["usd_try"] < 60)
        self.assertTrue(snap.values["eur_try"] > snap.values["usd_try"])

    def test_yahoo_used_for_fx_when_available(self):
        snap = fetch_snapshot(Sources(fake_get_json()))
        self.assertEqual(snap.sources["usd_try"], "Yahoo Finance")

    def test_full_fallback_chain(self):
        # gold-api ve Yahoo çökük: metaller Truncgil'den, kur Truncgil'den
        snap = fetch_snapshot(Sources(fake_get_json(fail=["gold-api", "yahoo"])))
        self.assertEqual(snap.sources["xau_usd"], "Truncgil")
        self.assertAlmostEqual(snap.values["xau_usd"], XAU, delta=XAU * 0.01)
        # Truncgil de çökük: kur open.er-api'den
        snap = fetch_snapshot(Sources(fake_get_json(fail=["yahoo", "truncgil"])))
        self.assertEqual(snap.sources["usd_try"], "open.er-api.com")
        self.assertEqual(snap.market, [])

    def test_everything_down(self):
        snap = fetch_snapshot(Sources(fake_get_json(fail=["http"])))
        self.assertIsNone(snap.values["xau_usd"])
        self.assertTrue(snap.errors)

    def test_sanity_rejects_garbage(self):
        def get(url, **_):
            if "gold-api" in url:
                return {"price": 0.0}
            return fake_get_json()(url)
        snap = fetch_snapshot(Sources(get))
        self.assertNotEqual(snap.sources["xau_usd"], "gold-api.com")

    def test_market_prices(self):
        snap = fetch_snapshot(Sources(fake_get_json()))
        names = [r["name"] for r in snap.market]
        self.assertIn("Çeyrek Altın", names)
        self.assertIn("Gram Gümüş", names)
        ceyrek = next(r for r in snap.market if r["code"] == "CEYREKALTIN")
        self.assertLess(ceyrek["buy"], ceyrek["sell"])

    def test_market_hidden_when_inconsistent(self):
        def get(url, **_):
            if "gold-api.com/price/XAU" in url:
                return {"price": XAU * 1.5}  # kuyumcu fiyatı ile tutarsız
            return fake_get_json()(url)
        snap = fetch_snapshot(Sources(get))
        self.assertEqual(snap.market, [])

    def test_backfill_without_eur(self):
        src = Sources(fake_get_json(fail=["EURTRY"]))
        rows = fetch_backfill(src, {"xau_usd": XAU, "xag_usd": XAG}, until=date(2026, 11, 25))
        self.assertTrue(rows and all(r["eur_try"] is None for r in rows))

    def test_backfill_basis_adjusted(self):
        src = Sources(fake_get_json())
        today = {"xau_usd": XAU, "xag_usd": XAG, "usd_try": 50.6}
        rows = fetch_backfill(src, today, until=date(2026, 11, 25))
        self.assertGreater(len(rows), 450)  # ~2 yıl
        # son geçmiş gün, bugünkü spot fiyata ayarlanmış olmalı
        self.assertAlmostEqual(rows[-1]["xau_usd"], XAU, delta=0.01)
        self.assertTrue(all(r["eur_try"] for r in rows))
        self.assertEqual(rows, sorted(rows, key=lambda r: r["date"]))


# ---------------------------------------------------------------- geçmiş

def row(d, xau=3500.0, xag=40.0, usd=50.0, eur=55.0):
    return {"date": d, "xau_usd": xau, "xag_usd": xag, "usd_try": usd,
            "eur_try": eur, "source": "t"}


class TestHistory(unittest.TestCase):
    def test_roundtrip_and_upsert(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "x", "h.csv")
            rows = history.upsert([], row("2026-11-23"))
            rows = history.upsert(rows, row("2026-11-24", eur=None))
            rows = history.upsert(rows, row("2026-11-24", xau=3600, eur=None))  # aynı gün
            history.save(p, rows)
            back = history.load(p)
            self.assertEqual(len(back), 2)
            self.assertEqual(back[1]["xau_usd"], 3600)
            self.assertIsNone(back[1]["eur_try"])

    def test_merge_backfill_keeps_own_rows(self):
        own = [row("2026-11-20", xau=1)]
        bf = [row("2026-11-19", xau=2), row("2026-11-20", xau=3)]
        out = history.merge_backfill(own, bf)
        self.assertEqual([r["xau_usd"] for r in out], [2, 1])

    def test_changes(self):
        t = date(2026, 11, 24)
        rows = [row("2025-12-31", xau=2000), row("2026-10-24", xau=3000),
                row("2026-11-17", xau=3400), row("2026-11-23", xau=3500),
                row("2026-11-24", xau=3570)]
        m = history.compute(rows, t)
        c = m["xau_usd"]["changes"]
        self.assertAlmostEqual(c["1g"], 2.0)
        self.assertAlmostEqual(c["1h"], (3570 / 3400 - 1) * 100)
        self.assertAlmostEqual(c["1a"], 19.0)
        self.assertAlmostEqual(c["ytd"], 78.5)
        self.assertIsNone(c["1y"])  # 1 yıllık veri yok
        g = m["gram_gold_try"]["value"]
        self.assertAlmostEqual(g, 3570 * 50 / OUNCE_GRAMS)
        self.assertEqual(m["xau_usd"]["low30"], 3400)

    def test_first_day(self):
        m = history.compute([row("2026-11-24")], date(2026, 11, 24))
        self.assertIsNone(m["xau_usd"]["changes"]["1g"])
        self.assertAlmostEqual(m["gold_silver_ratio"]["value"], 87.5)

    def test_missing_values(self):
        m = history.compute([row("2026-11-24", xag=None, eur=None)], date(2026, 11, 24))
        self.assertIsNone(m["gram_silver_try"]["value"])
        self.assertIsNone(m["gram_gold_eur"]["value"])
        self.assertIsNotNone(m["gram_gold_try"]["value"])


# ------------------------------------------------------- uçtan uca rapor

class TestEndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "SMTP_USER": "gonderen@example.com", "SMTP_PASSWORD": "abcd efgh ijkl mnop",
            "MAIL_TO": "a@example.com; b@example.com",
            "HISTORY_PATH": os.path.join(self.tmp.name, "data", "history.csv"),
            "HOLD_GOLD_GRAMS": "10,5", "HOLD_SILVER_GRAMS": "100",
        }, clear=False)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def build(self, now, fail=()):
        cfg = app.Config()
        out = os.path.join(self.tmp.name, "out")
        return cfg, app.build_report(cfg, Sources(fake_get_json(fail)), now, out, save=True)

    def test_config_parsing(self):
        cfg = app.Config()
        self.assertEqual(cfg.mail_to, ["a@example.com", "b@example.com"])
        self.assertEqual(cfg.smtp_password, "abcdefghijklmnop")
        self.assertEqual(cfg.holdings["gram_gold_try"], 10.5)
        self.assertEqual(cfg.smtp_port, 465)
        self.assertEqual(cfg.missing(), [])

    def test_full_report(self):
        now = datetime(2026, 11, 24, 9, 23, tzinfo=TR)
        cfg, (subject, text, html, png, cid, pdf_bytes) = self.build(now)
        self.assertIn("Gram altın", subject)
        self.assertIn("24.11.2026", subject)
        for s in ("Fiyatlar ve değişim", "Kuyumcu", "Çeyrek Altın", "Portföyüm",
                  "Altın / Gümüş Rasyosu", f"cid:{cid}", "yatırım danışmanlığı kapsamında değildir",
                  "Al-Sat Sinyalleri", "Strateji önerisi", "Sinyal karnesi", "Seviyeler",
                  "Pivot destek / direnç", "Ons Gümüş"):
            self.assertTrue(s in html, s)
        self.assertTrue(png and png.startswith(b"\x89PNG"))
        # geçmiş yüklendi: değişimler dolu olmalı
        rows = history.load(cfg.history_path)
        self.assertGreater(len(rows), 200)
        m = history.compute(rows, now.date())
        for key in ("gram_gold_try", "gram_silver_try", "gram_gold_eur", "eur_try"):
            for k in ("1g", "1h", "1a", "ytd", "1y"):
                self.assertIsNotNone(m[key]["changes"][k], (key, k))
        self.assertNotIn("Hafta sonu", html)
        self.assertTrue(os.path.exists(os.path.join(self.tmp.name, "out", "rapor.html")))

        msg = mailer.build_message(subject=subject, sender=cfg.mail_from,
                                   recipients=cfg.mail_to, text=text, html=html,
                                   chart_png=png, chart_cid=cid)
        types = [p.get_content_type() for p in msg.walk()]
        self.assertEqual(types, ["multipart/alternative", "text/plain",
                                 "multipart/related", "text/html", "image/png"])
        img = [p for p in msg.walk() if p.get_content_type() == "image/png"][0]
        self.assertEqual(img["Content-ID"], f"<{cid}>")
        self.assertEqual(msg["To"], "a@example.com, b@example.com")

    def test_second_day_uses_own_history(self):
        d1 = datetime(2026, 11, 24, 9, 0, tzinfo=TR)
        self.build(d1)
        # ertesi gün altın %2,5 yükselsin -> uyarı beklenir
        def get(url, **_):
            if "gold-api.com/price/XAU" in url:
                return {"price": XAU * 1.025}
            return fake_get_json(["yahoo"])(url)
        cfg = app.Config()
        subject, text, html, *_ = app.build_report(
            cfg, Sources(get), d1 + timedelta(days=1), os.path.join(self.tmp.name, "o"), True)
        self.assertTrue(subject.startswith("⚠️"))
        self.assertIn("sert hareket", html)
        self.assertIn("▲ %2,5", subject)

    def test_backfill_not_repeated_when_history_full(self):
        now = datetime(2026, 11, 24, 9, 0, tzinfo=TR)
        self.build(now)
        get = fake_get_json()
        app.build_report(app.Config(), Sources(get), now + timedelta(days=1),
                         os.path.join(self.tmp.name, "o"), True)
        self.assertFalse([u for u in get.calls if "range=2y" in u])

    def test_pivots_in_report(self):
        now = datetime(2026, 11, 24, 9, 23, tzinfo=TR)
        cfg, (subject, text, html, png, cid, pdf_bytes) = self.build(now)
        self.assertIn("📐 Pivot destek / direnç", html)
        self.assertIn("PİVOT DESTEK", text)
        self.assertTrue(os.path.exists(cfg.ohlc_path))
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))

    def test_pivot_failure_does_not_block_report(self):
        with mock.patch.object(app.pivots, "build", side_effect=RuntimeError("bozuk")):
            _, res = self.build(datetime(2026, 11, 24, 9, 0, tzinfo=TR))
        self.assertNotIn("Pivot destek", res[2])
        self.assertTrue(res[5].startswith(b"%PDF"))

    def test_signals_log(self):
        now = datetime(2026, 11, 24, 9, 0, tzinfo=TR)
        cfg, _ = self.build(now)
        self.build(now)  # aynı gün ikinci çalıştırma tekrar yazmamalı
        import csv
        with open(cfg.signals_path, encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 12)  # 4 seri x 3 vade
        self.assertEqual({r["horizon"] for r in rows}, {"g", "h", "a"})

    def test_signal_failure_does_not_block_report(self):
        with mock.patch.object(app.signals, "analyze", side_effect=ValueError("bozuk")):
            _, (subject, text, html, *_r) = self.build(datetime(2026, 11, 24, 9, 0, tzinfo=TR))
        self.assertIn("sinyalleri bugün hesaplanamadı", html)
        self.assertIn("Gram altın", subject)

    def test_signals_log_weekend_not_duplicated(self):
        fri = datetime(2026, 11, 27, 9, 0, tzinfo=TR)
        cfg, _ = self.build(fri)
        self.build(fri + timedelta(days=1))
        self.build(fri + timedelta(days=2))
        import csv
        with open(cfg.signals_path, encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 12)
        self.assertEqual({r["date"] for r in rows}, {"2026-11-27"})

    def test_signal_log_failure_is_silent(self):
        with mock.patch.object(app.history, "save_signals", side_effect=OSError("disk")):
            _, (subject, text, html, *_r) = self.build(datetime(2026, 11, 24, 9, 0, tzinfo=TR))
        self.assertNotIn("hesaplanamadı", html)
        self.assertIn("Al-Sat Sinyalleri", html)

    def test_gap_triggers_backfill(self):
        now = datetime(2026, 11, 24, 9, 0, tzinfo=TR)
        self.build(now)
        get = fake_get_json()
        later = now + timedelta(days=20)  # 20 gün çalışmadı
        app.build_report(app.Config(), Sources(get), later, os.path.join(self.tmp.name, "o"), True)
        self.assertTrue([u for u in get.calls if "range=5y" in u])

    def test_seed_history_is_valid(self):
        seed = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "data", "history.csv")
        rows = history.load(seed)
        self.assertGreater(len(rows), 1000)
        for r in rows:
            for k in ("xau_usd", "xag_usd", "usd_try"):
                lo, hi = __import__("rapor.providers", fromlist=["SANITY"]).SANITY[k]
                self.assertTrue(lo <= r[k] <= hi, (r["date"], k, r[k]))

    def test_pdf_report(self):
        now = datetime(2026, 11, 24, 9, 23, tzinfo=TR)
        cfg, (subject, text, html, png, cid, pdf_bytes) = self.build(now)
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))
        self.assertGreater(len(pdf_bytes), 20_000)
        import re
        pages = len(re.findall(rb"/Type\s*/Page[^s]", pdf_bytes))
        self.assertGreaterEqual(pages, 2)
        self.assertTrue(os.path.exists(os.path.join(self.tmp.name, "out",
                                                    "altin-gumus-rapor-2026-11-24.pdf")))
        msg = mailer.build_message(subject=subject, sender="u@example.com", recipients=["a@b.c"],
                                   text=text, html=html, chart_png=png, chart_cid=cid,
                                   attachments=[("rapor.pdf", pdf_bytes, "application/pdf")])
        parts = {p.get_content_type(): p for p in msg.walk()}
        self.assertEqual(msg.get_content_type(), "multipart/mixed")
        self.assertIn("text/html", parts)
        self.assertIn("image/png", parts)
        self.assertEqual(parts["application/pdf"].get_filename(), "rapor.pdf")
        self.assertEqual(parts["application/pdf"].get_content(), pdf_bytes)

    def test_pdf_without_signals_or_history(self):
        _, res = self.build(datetime(2026, 11, 24, 9, 0, tzinfo=TR), fail=["yahoo"])
        self.assertTrue(res[5].startswith(b"%PDF"))

    def test_pdf_failure_does_not_block_report(self):
        with mock.patch.object(app.pdf, "render_pdf", side_effect=RuntimeError("font yok")):
            _, res = self.build(datetime(2026, 11, 24, 9, 0, tzinfo=TR))
        self.assertIsNone(res[5])
        self.assertIn("Gram altın", res[0])

    def test_weekend_note(self):
        sat = datetime(2026, 11, 28, 9, 0, tzinfo=TR)
        _, (subject, text, html, *_rest) = self.build(sat)
        self.assertIn("Hafta sonu", html)

    def test_no_history_source(self):
        # Yahoo tamamen kapalı: geçmiş yüklenemez ama rapor yine çıkar
        _, (subject, text, html, png, cid, pdf_bytes) = self.build(
            datetime(2026, 11, 24, 9, 0, tzinfo=TR), fail=["yahoo"])
        self.assertIn("Geçmiş fiyat verisi henüz yüklenemedi", html)
        self.assertIsNone(png)  # tek günlük veriyle grafik çizilmez
        self.assertNotIn("cid:", html)

    def test_total_failure_raises(self):
        with self.assertRaises(RuntimeError):
            self.build(datetime(2026, 11, 24, 9, 0, tzinfo=TR), fail=["http"])


# ---------------------------------------------------------------- sinyaller

def real_rows():
    return fetch_backfill(Sources(fake_get_json()), {"xau_usd": XAU, "xag_usd": XAG},
                          until=date(2026, 11, 25))


class TestIndicators(unittest.TestCase):
    def test_sma_ema(self):
        self.assertEqual(sg.sma([1, 2, 3, 4], 2), [None, 1.5, 2.5, 3.5])
        e = sg.ema([1, 2, 3, 4, 5], 3)
        self.assertEqual(e[:2], [None, None])
        self.assertAlmostEqual(e[2], 2.0)
        self.assertAlmostEqual(e[3], 3.0)

    def test_rsi_extremes(self):
        self.assertEqual(sg.rsi(list(range(1, 40)))[-1], 100.0)
        self.assertAlmostEqual(sg.rsi(list(range(40, 1, -1)))[-1], 0.0)
        zig = [10 + (i % 2) for i in range(60)]
        self.assertAlmostEqual(sg.rsi(zig)[-1], 50.0, delta=5)

    def test_macd_constant_is_zero(self):
        line, sig, hist = sg.macd([5.0] * 60)
        self.assertAlmostEqual(line[-1], 0)
        self.assertAlmostEqual(hist[-1], 0)

    def test_labels(self):
        cases = {60: "GÜÇLÜ AL", 30: "ORTA AL", 12: "ZAYIF AL", 0: "NÖTR",
                 -12: "ZAYIF SAT", -30: "ORTA SAT", -70: "GÜÇLÜ SAT"}
        for score, lab in cases.items():
            self.assertEqual(sg.label_for(score)[0], lab)


class TestSignals(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rows = real_rows()
        cls.closes = [history.metric(r, "xau_usd") for r in rows]
        cls.an = sg.Analyzer(cls.closes)

    def test_no_lookahead(self):
        """Geçmiş bir günün sinyali, sonraki veriler eklense de değişmemeli."""
        for i in (300, 700, len(self.closes) - 30):
            cut = sg.Analyzer(self.closes[:i + 1])
            for hz in sg.HORIZONS:
                a, b = self.an.signal(i, hz), cut.signal(i, hz)
                self.assertAlmostEqual(a.score, b.score, places=6, msg=(i, hz))

    def test_insufficient_history(self):
        short = sg.Analyzer(self.closes[:60])
        self.assertIsNotNone(short.signal(59, "g"))
        self.assertIsNone(short.signal(59, "a"))  # SMA200 için veri yok

    def test_scores_in_range_and_plans_consistent(self):
        for i in range(250, len(self.closes), 37):
            for hz in sg.HORIZONS:
                s = self.an.signal(i, hz)
                self.assertTrue(-100 <= s.score <= 100)
                pl = self.an.plan(i, s)
                p = pl["price"]
                self.assertLess(pl["support"], p)
                self.assertGreater(pl["resistance"], p)
                self.assertLess(pl["stop"], p)
                self.assertGreater(pl["target"], p)
                cap = {"g": 0.04, "h": 0.08, "a": 0.12}[hz]
                self.assertGreaterEqual(pl["stop"], p * (1 - 1.5 * cap) - 1e-9)

    def test_stop_always_below_support_and_target_bounded(self):
        """İnceleme bulgusu: zarar-kes destek seviyesinin üstünde kalmamalı; hedef aşırı uzak olmamalı."""
        rows = real_rows()
        for key in ("gram_gold_try", "gram_silver_try", "xag_usd"):
            closes = [history.metric(r, key) for r in rows]
            an = sg.Analyzer(closes)
            for i in range(210, len(closes)):
                for hz in sg.HORIZONS:
                    s = an.signal(i, hz)
                    if not s:
                        continue
                    pl = an.plan(i, s)
                    p = pl["price"]
                    cap = {"g": 0.04, "h": 0.08, "a": 0.12}[hz]
                    self.assertLess(pl["stop"], pl["support"], (key, i, hz))
                    self.assertLessEqual(pl["target"], p * (1 + 2 * cap) + 1e-6, (key, i, hz))

    def test_flat_prices_are_neutral(self):
        an = sg.Analyzer([100.0] * 300)
        for hz in sg.HORIZONS:
            s = an.signal(299, hz)
            self.assertEqual(s.label, "NÖTR", (hz, s.score, [f.text for f in s.factors]))
            self.assertFalse(any("düşüyor" in f.text for f in s.factors))
        self.assertEqual(sg.rsi([5.0] * 30)[-1], 50.0)

    def test_weekly_rsi_continuous(self):
        an = self.an
        # 30 ve 70 sınırlarında sıçrama olmamalı: skor fonksiyonunu doğrudan sına
        import types
        def score_for(wr):
            fake = types.SimpleNamespace(**{k: getattr(an, k) for k in vars(an)})
            fake.weekly_rsi = lambda i: wr
            fake.roc_z = an.roc_z
            fake.vol = an.vol
            f = sg.Analyzer.factors(fake, 700, "h")
            return next(x.score for x in f if x.name == "Haftalık RSI")
        for edge in (30, 70):
            self.assertAlmostEqual(score_for(edge - 0.01), score_for(edge + 0.01), places=2)

    def test_backtest_trend(self):
        up = [100 * (1.002 ** i) * (1 + 0.01 * ((i % 7) - 3) / 3) for i in range(600)]
        bt = sg.Analyzer(up).backtest("h")
        self.assertGreater(bt["buy"]["hit"], 90)
        self.assertGreater(bt["base_up"], 90)

    def test_backtest_real_data(self):
        bt = self.an.backtest("g")
        self.assertGreater(bt["n"], 1000)
        self.assertTrue(0 <= bt["buy"]["hit"] <= 100)

    def test_analyze(self):
        a = sg.analyze(real_rows(), history.metric)
        for key, *_ in sg.SERIES:
            e = a["series"][key]
            self.assertEqual(set(e["signals"]), {"g", "h", "a"})
        self.assertIsNotNone(a["ratio"])
        self.assertIsNotNone(a["fx"])

    def test_weekend_no_repeated_changes(self):
        rows = real_rows()
        last = rows[-1]["date"]
        a1 = sg.analyze(rows, history.metric, today="2099-01-03")  # son veri günü değil
        self.assertEqual(a1["changes"], [])
        a2 = sg.analyze(rows, history.metric, today=last)
        self.assertIsInstance(a2["changes"], list)

    def test_backtest_effective_n(self):
        bt = self.an.backtest("a")
        for side in ("buy", "sell"):
            st = bt[side]
            if st:
                self.assertLessEqual(st["eff_n"], st["n"])
                self.assertLessEqual(st["eff_n"], len(self.closes) / 60 + 1)
                self.assertGreaterEqual(st["runs"], 1)
        self.assertGreater(bt["start"], 0)  # değerlendirme ilk günden başlamaz (ısınma)

    def test_caution_only_without_edge(self):
        from rapor import render_signals as rs
        sig = sg.Signal("h", -40, "ORTA SAT", "Orta Sat", "sell2")
        base = {"unit": "₺", "signals": {"h": sig}}
        good = {**base, "rel": {"h": {"hit": 41, "base": 25, "edge": 16, "n": 100, "runs": 9, "eff_n": 7}}}
        bad = {**base, "rel": {"h": {"hit": 24, "base": 34, "edge": -10, "n": 100, "runs": 9, "eff_n": 7}}}
        self.assertIsNone(rs._caution(good, "h"))
        self.assertIn("kur artışı", rs._caution(bad, "h"))
        self.assertIn("hiç oluşmadı", rs.confidence({"none": True}))

    def test_analyze_short_history(self):
        a = sg.analyze(real_rows()[-80:], history.metric)
        e = a["series"]["gram_gold_try"]
        self.assertIsNotNone(e["signals"]["g"])
        self.assertIsNone(e["signals"]["a"])
        from rapor import render_signals as rs
        self.assertIn("Yetersiz veri", rs.html_panel(a))
        rs.html_strategy(a), rs.html_scorecard(a), rs.text_sections(a)  # hata vermemeli

    def test_analyze_too_short(self):
        a = sg.analyze(real_rows()[-10:], history.metric)
        self.assertIsNone(a["series"]["gram_gold_try"])
        from rapor import render_signals as rs
        rs.html_panel(a), rs.html_strategy(a), rs.text_sections(a)


# ------------------------------------------------------------------- pivot

from rapor import pivots as pvt  # noqa: E402
from rapor import render_pivots as rpv  # noqa: E402

SEED_OHLC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "data", "ohlc.csv")
PRICES = {"xau_usd": XAU, "gram_gold_try": XAU * 50.62 / OUNCE_GRAMS,
          "xag_usd": XAG, "gram_silver_try": XAG * 50.62 / OUNCE_GRAMS}


class TestPivots(unittest.TestCase):
    def test_classic_formula(self):
        lv = pvt.classic(110, 90, 100)
        self.assertEqual({k: round(v, 6) for k, v in lv.items()},
                         {"P": 100, "R1": 110, "S1": 90, "R2": 120, "S2": 80, "R3": 130, "S3": 70})

    def test_period_bounds(self):
        pw, pm = pvt._period_bounds(date(2026, 11, 24))         # Salı
        self.assertEqual(pw, (date(2026, 11, 16), date(2026, 11, 20)))
        self.assertEqual(pm, (date(2026, 10, 1), date(2026, 10, 31)))
        pw, _ = pvt._period_bounds(date(2026, 11, 28))          # Cumartesi: biten hafta
        self.assertEqual(pw, (date(2026, 11, 23), date(2026, 11, 27)))
        pw, pm = pvt._period_bounds(date(2027, 1, 4))           # Pazartesi, yıl dönümü
        self.assertEqual(pw, (date(2026, 12, 28), date(2027, 1, 1)))
        self.assertEqual(pm, (date(2026, 12, 1), date(2026, 12, 31)))

    def test_bar_date_dst(self):
        from rapor.providers import bar_date
        self.assertEqual(bar_date(1793073600), date(2026, 10, 27))  # New York yaz saati
        self.assertEqual(bar_date(1795496400), date(2026, 11, 24))  # New York kış saati
        self.assertEqual(bar_date(1795478400), date(2026, 11, 24))  # Londra / UTC

    def test_seed_and_compute(self):
        bars = pvt.load(SEED_OHLC)
        self.assertGreater(len(bars), 600)
        self.assertTrue(all(date.fromisoformat(b["date"]).weekday() < 6 for b in bars))
        t = pvt.compute(bars, date(2026, 11, 24), PRICES)
        for key, *_ in pvt.INSTRUMENTS:
            r = t[key]
            for pk, _n in pvt.PERIODS:
                per = r["periods"][pk]
                self.assertIsNotNone(per, (key, pk))
                lv = per["levels"]
                vals = [lv[x] for x in pvt.LEVELS]
                self.assertEqual(vals, sorted(vals, reverse=True), (key, pk))
                pos = per["position"]
                if pos["resistance"]:
                    self.assertGreater(lv[pos["resistance"]], r["price"])
                if pos["support"]:
                    self.assertLessEqual(lv[pos["support"]], r["price"])
        m = t["xau_usd"]["periods"]
        self.assertEqual((m["g"]["basis"]["from"], m["g"]["basis"]["to"]), ("2026-11-23", "2026-11-23"))
        self.assertEqual((m["h"]["basis"]["from"], m["h"]["basis"]["to"]), ("2026-11-16", "2026-11-20"))
        self.assertEqual((m["a"]["basis"]["from"], m["a"]["basis"]["to"]), ("2026-10-01", "2026-10-30"))
        # gram = ons x kur / 31,1035
        g, o = t["gram_gold_try"]["periods"]["g"]["basis"], m["g"]["basis"]
        # 23.11 için USD/TL çubuğu Yahoo verisinde yok: bir önceki günün kuru kullanılır
        usd = [b for b in bars if b["sym"] == "usd" and b["date"] <= "2026-11-23"][-1]["close"]
        self.assertAlmostEqual(g["close"], o["close"] * usd / OUNCE_GRAMS, places=6)

    def test_stale_cache_hides_daily(self):
        bars = [b for b in pvt.load(SEED_OHLC) if b["date"] <= "2026-11-19"]
        t = pvt.compute(bars, date(2026, 11, 24), PRICES)
        self.assertIsNone(t["xau_usd"]["periods"]["g"])        # 19.11 verisi dünün değil
        self.assertIsNone(t["xau_usd"]["periods"]["h"])        # Cuma kapanışı yok
        t3 = pvt.compute(bars, date(2026, 11, 24), PRICES, fresh={"xau", "xag", "usd"})
        self.assertIsNotNone(t3["xau_usd"]["periods"]["h"])    # taze veride tatil kabul
        t2 = pvt.compute(bars, date(2026, 11, 21), PRICES)     # Cumartesi
        self.assertIsNone(t2["xau_usd"]["periods"]["g"])       # Cuma (20.11) eksik

    def test_zero_range_bars_rejected(self):
        bad = {"date": "2026-11-20", "sym": "xag", "open": 40, "high": 40, "low": 40, "close": 40}
        self.assertFalse(pvt._valid(bad))
        with tempfile.TemporaryDirectory() as tmp:
            with open(f"{tmp}/o.csv", "w") as f:
                f.write("date,sym,open,high,low,close,source\n2026-11-20,xag,40,40,40,40,yahoo\n"
                        "2026-11-19,xag,40,41,39,40.5,yahoo\n")
            self.assertEqual([b["date"] for b in pvt.load(f"{tmp}/o.csv")], ["2026-11-19"])

    def test_slv_scaling(self):
        seed = pvt.load(SEED_OHLC)
        real = {b["date"]: b["close"] for b in seed if b["sym"] == "xag"}
        dates = sorted(real)[-30:]
        slv = {"status": "ok", "values": [
            {"datetime": d, "open": f"{real[d] / 1.1:.4f}", "high": f"{real[d] / 1.1 * 1.01:.4f}",
             "low": f"{real[d] / 1.1 * 0.99:.4f}", "close": f"{real[d] / 1.1:.4f}"} for d in dates]}

        def get(url, **_):
            if "symbol=SLV" in url:
                return slv
            if "twelvedata" in url and "XAG" in url:
                raise FetchError("HTTP Error 404")
            return fake_get_json()(url)
        src = Sources(get, fake_get_text())
        bars = pvt.slv_bars(src, "K", XAG, seed, date(2026, 11, 24))
        self.assertAlmostEqual(bars[-1]["close"], real[dates[-1]], delta=0.01)   # ölçek ≈ 1,1
        # kayıtta referans yoksa: spot / son tamamlanmış SLV kapanışı
        bars2 = pvt.slv_bars(src, "K", XAG, [], date(2026, 11, 24))
        self.assertAlmostEqual(bars2[-1]["close"], XAG, delta=0.01)
        # zincirde: XAG/USD yok -> SLV kullanılır; gerçek veri SLV ile ezilmez
        _, used = pvt.fetch_bars(src, {"xau_usd": XAU, "xag_usd": XAG, "usd_try": 50.6},
                                 date(2026, 11, 24), "K", seed)
        self.assertEqual(used["xag"], pvt.SLV_NAME)
        merged = pvt.merge(seed, bars, date(2026, 11, 24))
        kept = [b for b in merged if b["sym"] == "xag" and b["date"] == dates[-1]][0]
        self.assertNotEqual(kept["source"], pvt.SLV_SOURCE)

    def test_merge_and_roundtrip(self):
        old = [{"date": "2026-11-20", "sym": "xau", "open": 1, "high": 2, "low": 0.5, "close": 1.5, "source": "a"}]
        new = [{"date": "2026-11-20", "sym": "xau", "open": 1, "high": 3, "low": 0.5, "close": 2, "source": "b"},
               {"date": "2026-11-24", "sym": "xau", "open": 1, "high": 3, "low": 0.5, "close": 2, "source": "b"},
               {"date": "2020-01-01", "sym": "xau", "open": 1, "high": 3, "low": 0.5, "close": 2, "source": "b"}]
        out = pvt.merge(old, new, date(2026, 11, 24))
        self.assertEqual([(b["date"], b["high"]) for b in out], [("2026-11-20", 3)])
        with tempfile.TemporaryDirectory() as tmp:
            pvt.save(f"{tmp}/o.csv", out)
            self.assertEqual(pvt.load(f"{tmp}/o.csv")[0]["close"], 2.0)

    def test_yahoo_bars_basis_adjusted(self):
        src = Sources(fake_get_json())
        bars = pvt.yahoo_bars(src, "xau", XAU)
        last_meta = fixture("yahoo_gc.json")["chart"]["result"][0]["meta"]["regularMarketPrice"]
        raw_last = fixture("yahoo_gc.json")["chart"]["result"][0]["indicators"]["quote"][0]["close"][-1]
        self.assertAlmostEqual(bars[-1]["close"], raw_last * XAU / last_meta, places=2)
        self.assertTrue(all(pvt._valid(b) for b in bars))

    def test_stooq_parse_and_errors(self):
        src = Sources(fake_get_json(), fake_get_text())
        bars = pvt.stooq_bars(src, "xau", date(2026, 11, 24))
        self.assertEqual(len(bars), 100)
        bad = Sources(fake_get_json(), lambda url, **_: "No data")
        with self.assertRaises(ValueError):
            pvt.stooq_bars(bad, "xau", date(2026, 11, 24))

    def test_build_source_chain(self):
        today = date(2026, 11, 24)
        spot = {"xau_usd": XAU, "xag_usd": XAG, "usd_try": 50.62}
        with tempfile.TemporaryDirectory() as tmp:
            path = f"{tmp}/ohlc.csv"
            # 1) Yahoo çalışıyor
            pv = pvt.build(Sources(fake_get_json(), fake_get_text()), path, today, spot, PRICES, True)
            self.assertEqual(set(pv["sources"].values()), {"Yahoo Finance"})
            self.assertTrue(os.path.exists(path))
            # 2) Yahoo yok -> stooq
            pv = pvt.build(Sources(fake_get_json(["yahoo"]), fake_get_text()), path, today, spot, PRICES, True)
            self.assertEqual(set(pv["sources"].values()), {"stooq"})
            # 3) ikisi de yok -> kayıtlı veri, rapor yine pivot içerir
            pv = pvt.build(Sources(fake_get_json(["yahoo"]), fake_get_text(["stooq"])), path, today,
                           spot, PRICES, True)
            self.assertEqual(pv["sources"], {})
            self.assertEqual(set(pv["from_cache"]), {"xau", "xag", "usd"})
            self.assertIsNotNone(pv["table"]["xau_usd"]["periods"]["h"])
            self.assertIn("kayıtlı veri", rpv.html_pivots(pv))

    def test_twelvedata_parse(self):
        src = Sources(fake_get_json())
        bars = pvt.twelvedata_bars(src, "xau", "GIZLI-ANAHTAR")
        self.assertEqual(bars, sorted(bars, key=lambda b: b["date"]))
        self.assertEqual(bars[-1]["date"], "2026-11-24")
        self.assertTrue(all(b["source"] == "twelvedata" for b in bars))
        # Pazar çubuğu ve bugünün yarım çubuğu hesaba girmez
        t = pvt.compute(pvt.merge([], bars, date(2026, 11, 24)), date(2026, 11, 24), PRICES,
                        fresh={"xau"})
        self.assertEqual(t["xau_usd"]["periods"]["g"]["basis"]["to"], "2026-11-23")

    def test_twelvedata_errors_hide_key(self):
        key = "GIZLI-ANAHTAR-123"
        err = Sources(lambda url, **_: {"code": 401, "message": f"bad key {key}", "status": "error"})
        with self.assertRaises(ValueError) as cm:
            pvt.twelvedata_bars(err, "xau", key)
        self.assertNotIn(key, str(cm.exception))

        def boom(url, **_):
            raise FetchError(f"{url}: HTTP Error 401")
        with self.assertRaises(ValueError) as cm:
            pvt.twelvedata_bars(Sources(boom), "xau", key)
        self.assertNotIn(key, str(cm.exception))
        self.assertIn("***", str(cm.exception))

    def test_twelvedata_first_when_key_present(self):
        today = date(2026, 11, 24)
        spot = {"xau_usd": XAU, "xag_usd": XAG, "usd_try": 50.62}
        with tempfile.TemporaryDirectory() as tmp:
            get = fake_get_json()
            pv = pvt.build(Sources(get, fake_get_text()), f"{tmp}/o.csv", today, spot, PRICES,
                           True, api_key="K")
            self.assertEqual(set(pv["sources"].values()), {"Twelve Data"})
            self.assertFalse([u for u in get.calls if "yahoo" in u])
            self.assertIsNotNone(pv["table"]["gram_gold_try"]["periods"]["g"])
            # anahtar yoksa Twelve Data hiç çağrılmaz
            get2 = fake_get_json()
            pv2 = pvt.build(Sources(get2, fake_get_text()), f"{tmp}/o.csv", today, spot, PRICES, True)
            self.assertFalse([u for u in get2.calls if "twelvedata" in u])
            self.assertFalse(pv2["has_key"])
            # anahtar geçersizse Yahoo'ya düşer
            def bad_td(url, **kw):
                if "twelvedata" in url:
                    return {"status": "error", "message": "invalid key"}
                return fake_get_json()(url, **kw)
            pv3 = pvt.build(Sources(bad_td, fake_get_text()), f"{tmp}/o.csv", today, spot, PRICES,
                            True, api_key="K")
            self.assertEqual(set(pv3["sources"].values()), {"Yahoo Finance"})

    def test_missing_key_hint_when_cache_used(self):
        today = date(2026, 11, 24)
        spot = {"xau_usd": XAU, "xag_usd": XAG, "usd_try": 50.62}
        with tempfile.TemporaryDirectory() as tmp:
            import shutil
            shutil.copy(SEED_OHLC, f"{tmp}/o.csv")
            pv = pvt.build(Sources(fake_get_json(["yahoo"]), fake_get_text(["stooq"])),
                           f"{tmp}/o.csv", today, spot, PRICES, True)
            self.assertIn("TWELVEDATA_API_KEY", rpv.html_pivots(pv))

    def test_render_partial(self):
        bars = [b for b in pvt.load(SEED_OHLC) if b["sym"] != "xag"]
        pv = {"table": pvt.compute(bars, date(2026, 11, 24), PRICES), "sources": {}, "from_cache": []}
        html = rpv.html_pivots(pv)
        self.assertIn("Ons Altın", html)
        self.assertNotIn("Ons Gümüş", html)
        self.assertIn("PİVOT", rpv.text_pivots(pv))
        empty = {"table": pvt.compute([], date(2026, 11, 24), PRICES), "sources": {}, "from_cache": []}
        self.assertIn("alınamadı", rpv.html_pivots(empty))
        self.assertEqual(rpv.basis_label("a", pv["table"]["xau_usd"]["periods"]["a"]), "Ekim")
        self.assertEqual(rpv.basis_label("h", pv["table"]["xau_usd"]["periods"]["h"]), "16–20.11")


# ------------------------------------------------------------------- main

class TestMain(unittest.TestCase):
    def test_missing_config(self):
        with mock.patch.dict(os.environ, {"SMTP_USER": "", "SMTP_PASSWORD": "", "MAIL_TO": ""}):
            self.assertEqual(app.main([]), 2)

    def test_error_mail_on_failure(self):
        env = {"SMTP_USER": "u@example.com", "SMTP_PASSWORD": "x", "MAIL_TO": "a@example.com"}
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {**env, "HISTORY_PATH": f"{tmp}/h.csv"}), \
                mock.patch.object(app, "Sources", lambda: Sources(fake_get_json(["http"]))), \
                mock.patch.object(app.Config, "send") as send:
            self.assertEqual(app.main(["--out", f"{tmp}/out"]), 1)
            self.assertEqual(send.call_count, 1)
            self.assertIn("oluşturulamadı", send.call_args[0][0]["Subject"])

    def test_pdf_attached_and_optional(self):
        env = {"SMTP_USER": "u@example.com", "SMTP_PASSWORD": "x", "MAIL_TO": "a@example.com"}
        for flag, expected in (("", True), ("false", False)):
            with tempfile.TemporaryDirectory() as tmp, \
                    mock.patch.dict(os.environ, {**env, "HISTORY_PATH": f"{tmp}/h.csv",
                                                 "ATTACH_PDF": flag}), \
                    mock.patch.object(app, "Sources", lambda: Sources(fake_get_json())), \
                    mock.patch.object(app.Config, "send") as send:
                self.assertEqual(app.main(["--out", f"{tmp}/out"]), 0)
                msg = send.call_args[0][0]
                pdfs = [p for p in msg.walk() if p.get_content_type() == "application/pdf"]
                self.assertEqual(bool(pdfs), expected, flag)
                if pdfs:
                    self.assertTrue(pdfs[0].get_filename().startswith("altin-gumus-rapor-"))

    def test_success_sends_once(self):
        env = {"SMTP_USER": "u@example.com", "SMTP_PASSWORD": "x", "MAIL_TO": "a@example.com"}
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {**env, "HISTORY_PATH": f"{tmp}/h.csv"}), \
                mock.patch.object(app, "Sources", lambda: Sources(fake_get_json())), \
                mock.patch.object(app.Config, "send") as send:
            self.assertEqual(app.main(["--out", f"{tmp}/out"]), 0)
            self.assertEqual(send.call_count, 1)
            self.assertTrue(os.path.exists(f"{tmp}/h.csv"))

    def test_skip_weekends(self):
        env = {"SMTP_USER": "u", "SMTP_PASSWORD": "x", "MAIL_TO": "a@b.c", "SKIP_WEEKENDS": "true"}
        sat = datetime(2026, 11, 28, 9, 0, tzinfo=TR)
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(app, "istanbul_now", lambda: sat), \
                mock.patch.object(app.Config, "send") as send:
            self.assertEqual(app.main([]), 0)
            send.assert_not_called()


class TestMailer(unittest.TestCase):
    def msg(self):
        return mailer.build_message(subject="s", sender="u@example.com",
                                    recipients=["a@example.com"], text="t")

    def test_ssl_port(self):
        with mock.patch("smtplib.SMTP_SSL") as ssl_cls:
            mailer.send(self.msg(), host="h", port=465, user="u", password="p")
            s = ssl_cls.return_value.__enter__.return_value
            s.login.assert_called_once_with("u", "p")
            s.send_message.assert_called_once()

    def test_starttls_port(self):
        with mock.patch("smtplib.SMTP") as cls:
            mailer.send(self.msg(), host="h", port=587, user="u", password="p")
            cls.return_value.__enter__.return_value.starttls.assert_called_once()

    def test_auth_error_not_retried(self):
        with mock.patch("smtplib.SMTP_SSL") as cls, mock.patch("time.sleep"):
            cls.return_value.__enter__.return_value.login.side_effect = \
                smtplib.SMTPAuthenticationError(535, b"bad")
            with self.assertRaises(smtplib.SMTPAuthenticationError):
                mailer.send(self.msg(), host="h", port=465, user="u", password="p")
            self.assertEqual(cls.call_count, 1)

    def test_transient_error_retried(self):
        with mock.patch("smtplib.SMTP_SSL") as cls, mock.patch("time.sleep"):
            cls.side_effect = [OSError("ağ"), mock.MagicMock()]
            mailer.send(self.msg(), host="h", port=465, user="u", password="p")
            self.assertEqual(cls.call_count, 2)


if __name__ == "__main__":
    unittest.main()
