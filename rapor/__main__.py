"""Kullanım:

    python -m rapor              # raporu oluştur ve e-posta gönder
    python -m rapor --dry-run    # e-posta göndermeden out/ klasörüne yaz
    python -m rapor --test-email # sadece SMTP ayarlarını sınayan kısa bir e-posta

Ayarlar ortam değişkenlerinden okunur (README.md'ye bakın).
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import traceback
from datetime import datetime, timedelta, timezone

from . import chart, history, mailer, pdf, pivots, render, render_pivots, render_signals, signals
from .providers import Sources, fetch_backfill, fetch_snapshot

log = logging.getLogger("rapor")

# Bu kaynaklardan biri kullanıldıysa veri anlık sayılır; aksi hâlde raporda not düşülür.
GOOD = {"xau_usd": {"gold-api.com", "Yahoo Finance"},
        "xag_usd": {"gold-api.com", "Yahoo Finance"},
        "usd_try": {"Yahoo Finance", "Truncgil"},
        "eur_try": {"Yahoo Finance", "Truncgil"}}
NAMES = {"xau_usd": "ons altın", "xag_usd": "ons gümüş",
         "usd_try": "USD/TL", "eur_try": "EUR/TL"}


def istanbul_now() -> datetime:
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Europe/Istanbul"))
    except Exception:  # tzdata yoksa Türkiye sabit UTC+3
        return datetime.now(timezone(timedelta(hours=3)))


def env_float(name, default=None):
    v = os.environ.get(name, "").strip().replace(",", ".")
    if not v:
        return default
    try:
        return float(v)
    except ValueError:
        log.warning("%s geçersiz (%r), yok sayıldı", name, v)
        return default


def env_bool(name, default=False):
    v = os.environ.get(name, "").strip().lower()
    if not v:
        return default
    return v in ("1", "true", "yes", "evet", "on")


class Config:
    def __init__(self):
        e = os.environ.get
        self.smtp_host = e("SMTP_HOST", "").strip() or "smtp.gmail.com"
        self.smtp_port = int(e("SMTP_PORT", "").strip() or 465)
        self.smtp_user = e("SMTP_USER", "").strip()
        # Gmail uygulama şifresi boşluklu kopyalanabilir ("abcd efgh ..."): temizle
        self.smtp_password = e("SMTP_PASSWORD", "").replace(" ", "").strip()
        self.mail_to = [x.strip() for x in e("MAIL_TO", "").replace(";", ",").split(",")
                        if x.strip()]
        self.mail_from = e("MAIL_FROM", "").strip() or self.smtp_user
        self.alert_pct = env_float("ALERT_PCT", 2.0)
        self.chart_days = int(env_float("CHART_DAYS", 90))
        self.skip_weekends = env_bool("SKIP_WEEKENDS", False)
        self.attach_pdf = env_bool("ATTACH_PDF", True)
        self.twelvedata_key = e("TWELVEDATA_API_KEY", "").strip()
        self.holdings = {
            "gram_gold_try": env_float("HOLD_GOLD_GRAMS"),
            "gram_silver_try": env_float("HOLD_SILVER_GRAMS"),
        }
        self.history_path = e("HISTORY_PATH", "").strip() or "data/history.csv"
        self.signals_path = os.path.join(os.path.dirname(self.history_path) or ".", "signals.csv")
        self.ohlc_path = os.path.join(os.path.dirname(self.history_path) or ".", "ohlc.csv")

    def missing(self) -> list[str]:
        miss = []
        if not self.smtp_user:
            miss.append("SMTP_USER")
        if not self.smtp_password:
            miss.append("SMTP_PASSWORD")
        if not self.mail_to:
            miss.append("MAIL_TO")
        return miss

    def send(self, msg):
        mailer.send(msg, host=self.smtp_host, port=self.smtp_port,
                    user=self.smtp_user, password=self.smtp_password)


def build_report(cfg: Config, src: Sources, now: datetime, out_dir: str, save: bool):
    """Raporu oluşturur. (konu, metin, html, png, cid, pdf) döner; veri yoksa hata fırlatır."""
    today = now.date()
    snap = fetch_snapshot(src)
    v = snap.values
    if v["xau_usd"] is None or v["usd_try"] is None:
        raise RuntimeError("Temel veriler (ons altın / USD-TL) hiçbir kaynaktan alınamadı.\n"
                           + "\n".join(snap.errors))

    rows = history.load(cfg.history_path)
    notes = []
    # 1 yıldan kısa geçmiş varsa eksik günleri Yahoo'dan tamamlamayı dene
    # (başarısız olursa ertesi gün yeniden denenir; rapor yine gönderilir).
    past = [r for r in rows if r["date"] < today.isoformat()]
    if (not past or past[0]["date"] > (today - timedelta(days=366)).isoformat()
            or past[-1]["date"] < (today - timedelta(days=5)).isoformat()):  # boşluk var
        try:
            bf = fetch_backfill(src, v, until=today)
            rows = history.merge_backfill(rows, bf)
            log.info("geçmiş veri yüklendi: %d gün", len(bf))
        except Exception as e:
            log.warning("geçmiş veri alınamadı: %s", e)
            if len(past) < 7:
                notes.append("Geçmiş fiyat verisi henüz yüklenemedi; haftalık/aylık değişimler "
                             "birkaç gün içinde dolacak.")

    rows = history.upsert(rows, {
        "date": today.isoformat(),
        **{k: (round(v[k], 4) if v[k] is not None else None) for k in v},
        "source": "+".join(sorted(set(snap.sources.values()))),
    })
    if save:
        history.save(cfg.history_path, rows)

    m = history.compute(rows, today)

    if today.weekday() >= 5:
        notes.append("Hafta sonu uluslararası piyasalar kapalıdır; fiyatlar büyük ölçüde "
                     "Cuma kapanışını yansıtır.")
    missing = [NAMES[k] for k in v if v[k] is None]
    if missing:
        notes.append("Şu veriler alınamadı: " + ", ".join(missing) + ".")
    fallback = [f"{NAMES[k]} ({s})" for k, s in snap.sources.items() if s not in GOOD[k]]
    if fallback:
        notes.append("Ana kaynaklar yanıt vermedi, yedek kaynak kullanıldı (daha az güncel "
                     "olabilir): " + ", ".join(fallback) + ".")

    # Al-sat sinyalleri: bir hata olursa rapor sinyalsiz yine gönderilsin
    an, sig_top, sig_bottom, sig_text = None, "", "", ""
    try:
        an = signals.analyze(rows, history.metric, today.isoformat())
        sig_top = render_signals.html_panel(an) + render_signals.html_strategy(an)
        sig_bottom = render_signals.html_scorecard(an)
        sig_text = render_signals.text_sections(an)
    except Exception as e:
        log.exception("sinyaller hesaplanamadı: %s", e)
        an, sig_top, sig_bottom, sig_text = None, "", "", ""
        notes.append("Al-sat sinyalleri bugün hesaplanamadı (teknik hata); fiyat bilgileri günceldir.")
    if an and save:
        try:
            history.save_signals(cfg.signals_path, an)
        except Exception as e:  # kayıt hatası raporu etkilemesin
            log.warning("sinyal kaydı yazılamadı: %s", e)

    # Pivot destek/direnç seviyeleri: hata olursa rapor pivotsuz gönderilir
    pv, pv_html, pv_text = None, "", ""
    try:
        pv = pivots.build(src, cfg.ohlc_path, today, spot=v,
                          prices={k: m[k]["value"] for k in
                                  ("xau_usd", "gram_gold_try", "xag_usd", "gram_silver_try")},
                          save_cache=save, api_key=cfg.twelvedata_key)
        pv_html = render_pivots.html_pivots(pv)
        pv_text = render_pivots.text_pivots(pv)
    except Exception as e:
        log.exception("pivotlar hesaplanamadı: %s", e)
        pv, pv_html, pv_text = None, "", ""

    alert_lines = render.alerts(m, cfg.alert_pct)
    holdings = render.holdings_rows(m, {k: g for k, g in cfg.holdings.items() if g})
    png = chart.render_png(rows, today, cfg.chart_days)
    cid = "grafik@altin-gumus-rapor" if png else None

    subject = render.subject(m, now, bool(alert_lines),
                             render_signals.headline(an) if an else "",
                             bool(an and an["changes"]))
    html = render.render_html(m=m, now=now, snap=snap, notes=notes, alert_lines=alert_lines,
                              holdings=holdings, chart_cid=cid,
                              signals_top=sig_top + pv_html, signals_bottom=sig_bottom)
    text = render.render_text(m=m, now=now, snap=snap, notes=notes,
                              alert_lines=alert_lines, holdings=holdings,
                              signals_text="\n\n".join(x for x in (sig_text, pv_text) if x))

    # PDF: oluşturulamazsa rapor PDF'siz gönderilir
    pdf_bytes = None
    try:
        pdf_bytes = pdf.render_pdf(m=m, now=now, snap=snap, notes=notes, alert_lines=alert_lines,
                                   holdings=holdings, analysis=an, chart_png=png, pivots=pv)
    except Exception as e:
        log.exception("PDF oluşturulamadı: %s", e)

    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "rapor.html"), "w", encoding="utf-8") as f:
        # tarayıcıda önizleme için grafiği dosyaya bağla
        f.write(html.replace(f"cid:{cid}", "grafik.png") if cid else html)
    with open(os.path.join(out_dir, "rapor.txt"), "w", encoding="utf-8") as f:
        f.write(subject + "\n\n" + text)
    if png:
        with open(os.path.join(out_dir, "grafik.png"), "wb") as f:
            f.write(png)
    if pdf_bytes:
        with open(os.path.join(out_dir, pdf.pdf_filename(now)), "wb") as f:
            f.write(pdf_bytes)
    return subject, text, html, png, cid, pdf_bytes


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m rapor")
    ap.add_argument("--dry-run", action="store_true", help="e-posta gönderme, out/ klasörüne yaz")
    ap.add_argument("--no-save", action="store_true", help="geçmiş dosyasını güncelleme")
    ap.add_argument("--test-email", action="store_true", help="SMTP ayarlarını sına")
    ap.add_argument("--out", default="out")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    cfg = Config()
    now = istanbul_now()

    if not args.dry_run:
        miss = cfg.missing()
        if miss:
            log.error("Eksik ayar(lar): %s — GitHub > Settings > Secrets and variables > "
                      "Actions bölümünden ekleyin.", ", ".join(miss))
            return 2

    if args.test_email:
        msg = mailer.build_message(
            subject="✅ Altın & Gümüş Raporu – test e-postası",
            sender=cfg.mail_from, recipients=cfg.mail_to,
            text=f"SMTP ayarlarınız çalışıyor. ({now:%d.%m.%Y %H:%M})")
        cfg.send(msg)
        return 0

    if cfg.skip_weekends and now.weekday() >= 5:
        log.info("Hafta sonu – SKIP_WEEKENDS açık olduğu için rapor gönderilmedi.")
        return 0

    try:
        subject, text, html, png, cid, pdf_bytes = build_report(
            cfg, Sources(), now, args.out, save=not args.no_save)
    except Exception as e:
        log.error("Rapor oluşturulamadı: %s", e)
        traceback.print_exc()
        if not args.dry_run:
            try:
                cfg.send(mailer.build_message(
                    subject=f"⚠️ Altın & Gümüş Raporu oluşturulamadı – {now:%d.%m.%Y}",
                    sender=cfg.mail_from, recipients=cfg.mail_to,
                    text=("Bugünkü rapor oluşturulurken hata oluştu. Sistem yarın tekrar "
                          "deneyecek; GitHub Actions sekmesinden 'Run workflow' ile elle de "
                          f"çalıştırabilirsiniz.\n\nHata:\n{e}")))
            except Exception as e2:
                log.error("Hata e-postası da gönderilemedi: %s", e2)
        return 1

    log.info("Konu: %s", subject)
    if args.dry_run:
        log.info("Deneme modu: e-posta gönderilmedi, çıktı %s/ klasöründe.", args.out)
        return 0

    attachments = []
    if pdf_bytes and cfg.attach_pdf:
        attachments.append((pdf.pdf_filename(now), pdf_bytes, "application/pdf"))
    msg = mailer.build_message(subject=subject, sender=cfg.mail_from, recipients=cfg.mail_to,
                               text=text, html=html, chart_png=png, chart_cid=cid,
                               attachments=attachments)
    try:
        cfg.send(msg)
    except Exception as e:
        log.error("%s", e)
        if "Authentication" in type(e).__name__ or "535" in str(e):
            log.error("Gmail kullanıyorsanız normal şifre değil 16 haneli 'Uygulama şifresi' "
                      "gerekir (README > Adım 1).")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
