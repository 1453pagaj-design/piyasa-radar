"""
Piyasa Radar - 7/24 Bulut Tarama, Pozisyon Takibi ve Dashboard Güncelleyici
Yazar: Mesut Tazım
"""

import json
import os
from datetime import datetime, timezone
import requests

from config import ACTIVE_POSITIONS, STATE_DIR, WATCHLISTS
from data_feed import fetch_ohlcv
from indicators import analyze_asset
from web_server import collect_market_scan, write_snapshot_js
from ntfy_notify import send_ntfy

ALERT_STATE_FILE = os.path.join(STATE_DIR, "cloud_alerts.json")
BINANCE_TICKERS = [
    "https://api.binance.com/api/v3/ticker/price",
    "https://data-api.binance.vision/api/v3/ticker/price",
]


def _load_state() -> dict:
    if not os.path.exists(ALERT_STATE_FILE):
        return {}
    try:
        with open(ALERT_STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_state(state: dict) -> None:
    with open(ALERT_STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)


def _get_binance_price(symbol: str) -> float:
    last_exc = None
    for url in BINANCE_TICKERS:
        try:
            r = requests.get(url, params={"symbol": symbol}, timeout=10)
            if r.status_code == 200:
                return float(r.json()["price"])
            last_exc = RuntimeError(f"HTTP {r.status_code} ({url})")
        except Exception as exc:
            last_exc = exc
    raise last_exc or RuntimeError(f"Fiyat alınamadı: {symbol}")


def check_active_positions(state: dict) -> list:
    alerts = []
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    for pos in ACTIVE_POSITIONS:
        try:
            eth_usdt = _get_binance_price(pos["symbol_binance"])
            usdt_try = _get_binance_price(pos["usdt_try_symbol"])
            cur_try = eth_usdt * usdt_try
        except Exception as exc:
            print(f"Fiyat alınamadı ({pos['pair_label']}): {exc}")
            continue

        pnl_pct = ((cur_try - pos["entry_try"]) / pos["entry_try"]) * 100.0
        pnl_try = (cur_try - pos["entry_try"]) * pos["quantity"]
        print(
            f"[POZİSYON] {pos['pair_label']}: {cur_try:,.0f} TRY "
            f"(Giriş: {pos['entry_try']:,.0f} | K/Z: {pnl_try:+.2f} TRY / {pnl_pct:+.2f}%)"
        )

        # 1. Hedef Ulaştı
        if cur_try >= pos["target_try"]:
            key = f"{today}:{pos['pair_label']}:TARGET"
            if key not in state:
                msg = (
                    f"{pos['pair_label']} hedefe ulaştı: {cur_try:,.0f} TRY "
                    f"(Hedef: {pos['target_try']:,.0f} TRY | K/Z: {pnl_try:+.2f} TRY, {pnl_pct:+.2f}%). "
                    f"Kâr almayı değerlendir."
                )
                send_ntfy(f"HEDEF: {pos['pair_label']}", msg, priority="high", tags="moneybag")
                state[key] = cur_try
                alerts.append(msg)

        # 2. Stop'u Kâra Çekme Bölgesi (Breakeven)
        elif cur_try >= pos["breakeven_trigger_try"]:
            key = f"{today}:{pos['pair_label']}:BREAKEVEN"
            if key not in state:
                msg = (
                    f"{pos['pair_label']} {cur_try:,.0f} TRY seviyesinde ({pnl_pct:+.2f}%). "
                    f"Stop-Loss emrini giriş seviyesine ({pos['entry_try']:,.0f} TRY) çekerek risksiz hale getirebilirsin."
                )
                send_ntfy(f"STOP GÜNCELLE: {pos['pair_label']}", msg, priority="default", tags="shield")
                state[key] = cur_try
                alerts.append(msg)

        # 3. Stop'a Yaklaşma Uyarısı (%0.8 yakınlık)
        elif cur_try <= pos["stop_try"] * 1.008:
            key = f"{today}:{pos['pair_label']}:NEAR_STOP"
            if key not in state:
                msg = (
                    f"{pos['pair_label']} Stop-Loss bölgesine yaklaştı: {cur_try:,.0f} TRY "
                    f"(Aktif Stop: {pos['stop_try']:,.0f} TRY | K/Z: {pnl_try:+.2f} TRY)."
                )
                send_ntfy(f"STOP UYARISI: {pos['pair_label']}", msg, priority="high", tags="warning")
                state[key] = cur_try
                alerts.append(msg)

    return alerts


def run_cloud_cycle():
    print(f"=== PİYASA RADAR BULUT DÖNGÜSÜ ({datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}) ===")
    state = _load_state()

    # 1. Aktif pozisyonları kontrol et
    check_active_positions(state)

    # 2. Canlı 1D genel taramayı güncelle (Dashboard için)
    scan_1d = collect_market_scan(market="all", interval="1d")

    # Mevcut backtestleri snapshot_data.js içinden koru
    existing_bt = []
    snap_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "snapshot_data.js")
    if os.path.exists(snap_path):
        try:
            raw = open(snap_path, "r", encoding="utf-8").read()
            json_part = raw.split("window.PIYASA_SNAPSHOT =", 1)[1].strip().rstrip(";")
            existing_bt = json.loads(json_part).get("backtests", [])
        except Exception:
            existing_bt = []

    write_snapshot_js(scan_1d, existing_bt)
    print(f"Dashboard güncellendi: {scan_1d['count']} varlık.")

    # 3. Kripto 4H güçlü sinyal kontrolü (85+ skor)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    strong_4h = []
    for sym in WATCHLISTS["kripto"]:
        try:
            data = fetch_ohlcv(sym, interval="4h", days=120)
            res = analyze_asset(data)
            if res["score"] >= 85:
                key = f"{today}:4H:{sym}"
                if key not in state:
                    strong_4h.append(res)
                    state[key] = res["score"]
        except Exception:
            continue

    if strong_4h:
        lines = [
            f"{r['symbol']}: {r['price']:.4g} USDT (Skor {r['score']}/100 | Stop {r['stop_loss']:.4g} | Hedef {r['take_profit']:.4g})"
            for r in strong_4h[:5]
        ]
        send_ntfy(
            "Yeni 4H Kripto Sinyali",
            "\n".join(lines),
            priority="default",
            tags="bell",
        )
        print(f"ntfy bildirimi gönderildi: {len(strong_4h)} yeni 4H sinyal.")

    _save_state(state)
    print("Bulut döngüsü tamamlandı.")


if __name__ == "__main__":
    run_cloud_cycle()
