"""E-postaya gömülen fiyat grafiği (PNG). matplotlib yoksa grafik atlanır."""
from __future__ import annotations

import io
import logging
from datetime import date, timedelta

from . import history

log = logging.getLogger(__name__)

GOLD = "#B8860B"
SILVER = "#6B7280"


def render_png(rows: list[dict], today: date, days: int = 90) -> bytes | None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.dates as mdates
        import matplotlib.pyplot as plt
    except Exception as e:  # kurulu değilse rapor yine gönderilir
        log.warning("matplotlib yok, grafik atlandı: %s", e)
        return None

    since = today - timedelta(days=days)
    panels = [
        ("gram_gold_try", f"Gram Altın (₺) – son {days} gün", GOLD),
        ("gram_silver_try", f"Gram Gümüş (₺) – son {days} gün", SILVER),
    ]
    data = []
    for k, t, c in panels:
        # 50 günlük ortalama tüm (hafta içi) geçmiş üzerinden hesaplanıp pencereye kırpılır
        allx, ally = history.series([r for r in rows if date.fromisoformat(r["date"]).weekday() < 5],
                                    k, date.min)
        ma = [sum(ally[j - 49:j + 1]) / 50 if j >= 49 else None for j in range(len(ally))]
        xs = [x for x in allx if x >= since]
        off = len(allx) - len(xs)
        ys, ms = ally[off:], ma[off:]
        data.append(((xs, ys), t, c, ms))
    if all(len(xs) < 2 for (xs, _), _, _, _ in data):
        return None

    try:
        fig, axes = plt.subplots(2, 1, figsize=(7, 5.2), dpi=110)
        for ax, ((xs, ys), title, color, ms) in zip(axes, data):
            ax.set_title(title, loc="left", fontsize=11, color="#111827")
            if len(xs) >= 2:
                ax.plot(xs, ys, color=color, linewidth=2, label="Fiyat")
                mx = [x for x, m in zip(xs, ms) if m is not None]
                if len(mx) >= 2:
                    ax.plot(mx, [m for m in ms if m is not None], color="#2563EB",
                            linewidth=1.2, linestyle="--", label="50 günlük ort.")
                    ax.legend(loc="lower right", bbox_to_anchor=(1.0, 1.0), ncol=2,
                              fontsize=8, frameon=False, borderaxespad=0.2)
                ax.fill_between(xs, ys, min(ys), color=color, alpha=0.10)
                ax.scatter([xs[-1]], [ys[-1]], color=color, s=18, zorder=3)
                ax.annotate(f"{ys[-1]:,.2f}".replace(",", "X").replace(".", ",").replace("X", "."),
                            (xs[-1], ys[-1]), textcoords="offset points",
                            xytext=(-8, 10), ha="right", fontsize=9, color=color,
                            fontweight="bold",
                            bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none", alpha=0.9))
            else:
                ax.text(0.5, 0.5, "Yeterli veri yok", ha="center", va="center",
                        transform=ax.transAxes, color="#9CA3AF")
            ax.grid(True, color="#E5E7EB", linewidth=0.8)
            for s in ("top", "right"):
                ax.spines[s].set_visible(False)
            for s in ("left", "bottom"):
                ax.spines[s].set_color("#D1D5DB")
            ax.tick_params(colors="#4B5563", labelsize=8)
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m"))
            ax.yaxis.set_major_formatter(
                matplotlib.ticker.FuncFormatter(
                    lambda v, _: f"{v:,.0f}".replace(",", ".") if v >= 20
                    else f"{v:.2f}".replace(".", ",")))
        fig.tight_layout(h_pad=1.6)
        buf = io.BytesIO()
        fig.savefig(buf, format="png", facecolor="white")
        plt.close(fig)
        return buf.getvalue()
    except Exception as e:
        log.warning("grafik çizilemedi: %s", e)
        return None
