"""
Piyasa Radar - Telegram Bildirim ve Tekrar Önleme Modülü
Yazar: Mesut Tazım
"""

import json
import os
from datetime import datetime
import requests

from config import STATE_DIR, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID

SENT_FILE = os.path.join(STATE_DIR, "sent_alerts.json")


def send_telegram_message(text: str, chat_id: str = None) -> bool:
    cid = chat_id or TELEGRAM_CHAT_ID
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": cid,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    resp = requests.post(url, json=payload, timeout=15)
    return resp.ok


def _load_sent() -> dict:
    if not os.path.exists(SENT_FILE):
        return {}
    try:
        with open(SENT_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_sent(data: dict) -> None:
    with open(SENT_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def format_scan_telegram(results: list, title: str = "Piyasa Radar Taraması") -> str:
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [f"<b>{title}</b> ({now_str})", ""]
    for r in results:
        lines.append(
            f"• <b>{r['symbol']}</b> | Skor: <b>{r['score']}/100</b> ({r['signal']})\n"
            f"  Fiyat: {r['price']:.4g} {r['currency']} (1G: {r['chg_1d']:+.2f}% | RSI: {r['rsi14']:.1f})\n"
            f"  Stop: {r['stop_loss']:.4g} (-%{r['stop_pct']:.1f}) | Hedef: {r['take_profit']:.4g}"
        )
    lines.append("\n<i>Not: Yatırım tavsiyesi değildir; risk yönetimi (%1-2) esastır.</i>")
    return "\n".join(lines)


def notify_new_signals(results: list, min_score: int = 75) -> int:
    """
    Aynı gün aynı sembol için tekrarlı bildirim atmadan yeni güçlü sinyalleri Telegram'a iletir.
    """
    today = datetime.now().strftime("%Y-%m-%d")
    sent = _load_sent()
    fresh = []

    for r in results:
        if r["score"] < min_score:
            continue
        key = f"{today}:{r['symbol']}:{r['signal']}"
        if key not in sent:
            fresh.append(r)
            sent[key] = datetime.now().strftime("%H:%M")

    if not fresh:
        return 0

    msg = format_scan_telegram(fresh, title="YENİ GÜÇLÜ SİNYAL")
    ok = send_telegram_message(msg)
    if ok:
        _save_sent(sent)
        return len(fresh)
    return 0
