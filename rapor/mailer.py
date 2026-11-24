"""SMTP ile e-posta gönderimi (Gmail, Outlook, Yandex vb.)."""
from __future__ import annotations

import logging
import smtplib
import ssl
import time
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

log = logging.getLogger(__name__)


def build_message(*, subject: str, sender: str, recipients: list[str],
                  text: str, html: str | None = None,
                  chart_png: bytes | None = None, chart_cid: str | None = None,
                  attachments: list[tuple[str, bytes, str]] = ()) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr(("Altın & Gümüş Raporu", sender))
    msg["To"] = ", ".join(recipients)
    msg["Message-ID"] = make_msgid(domain=sender.split("@")[-1] or None)
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
        if chart_png and chart_cid:
            # HTML içinde <img src="cid:..."> ile gösterilir
            msg.get_payload()[1].add_related(
                chart_png, maintype="image", subtype="png",
                cid=f"<{chart_cid}>", filename="grafik.png")
    for name, data, mime in attachments:
        maintype, subtype = mime.split("/", 1)
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=name)
    return msg


def send(msg: EmailMessage, *, host: str, port: int, user: str, password: str,
         retries: int = 3) -> None:
    ctx = ssl.create_default_context()
    last: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            if port == 465:
                with smtplib.SMTP_SSL(host, port, context=ctx, timeout=30) as s:
                    s.login(user, password)
                    s.send_message(msg)
            else:
                with smtplib.SMTP(host, port, timeout=30) as s:
                    s.ehlo()
                    s.starttls(context=ctx)
                    s.ehlo()
                    s.login(user, password)
                    s.send_message(msg)
            log.info("e-posta gönderildi: %s", msg["To"])
            return
        except smtplib.SMTPAuthenticationError:
            # Yanlış şifre tekrar denemekle düzelmez
            raise
        except Exception as e:
            last = e
            log.warning("gönderim denemesi %d başarısız: %s", attempt, e)
            if attempt < retries:
                time.sleep(5 * attempt)
    raise RuntimeError(f"E-posta gönderilemedi: {last}")
