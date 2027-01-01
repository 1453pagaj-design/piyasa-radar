"""
Piyasa Radar - Yerel Web Sunucusu ve Canlı API + Statik Veri Gömme
Yazar: Mesut Tazım
"""

import json
import os
import threading
import webbrowser
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

from config import BASE_DIR, REPORTS_DIR, WATCHLISTS
from data_feed import fetch_ohlcv
from indicators import analyze_asset
from backtest import run_backtest, STRATEGIES
from telegram_notify import send_telegram_message, format_scan_telegram

SNAPSHOT_FILE = os.path.join(BASE_DIR, "snapshot_data.js")


def collect_market_scan(market: str = "all", interval: str = "1d") -> dict:
    if market == "all":
        symbols = WATCHLISTS["kripto"] + WATCHLISTS["bist"] + WATCHLISTS["abd"]
    else:
        symbols = WATCHLISTS.get(market, WATCHLISTS["kripto"])

    results = []
    errors = []
    for sym in symbols:
        try:
            data = fetch_ohlcv(sym, interval=interval, days=320)
            results.append(analyze_asset(data))
        except Exception as exc:
            errors.append({"symbol": sym, "error": str(exc)})

    results.sort(key=lambda x: x["score"], reverse=True)
    return {
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "market": market,
        "interval": interval,
        "count": len(results),
        "results": results,
        "errors": errors,
    }


def write_snapshot_js(scan_payload: dict, backtest_samples: list) -> str:
    payload = {
        "scan": scan_payload,
        "backtests": backtest_samples,
    }
    js_content = "window.PIYASA_SNAPSHOT = " + json.dumps(
        payload, ensure_ascii=False, indent=2, default=lambda o: o.item() if hasattr(o, "item") else str(o)
    ) + ";\n"
    with open(SNAPSHOT_FILE, "w", encoding="utf-8") as f:
        f.write(js_content)
    return SNAPSHOT_FILE


class RadarHTTPHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=BASE_DIR, **kwargs)

    def _send_json(self, obj: dict, status: int = 200):
        body = json.dumps(
            obj, ensure_ascii=False, default=lambda o: o.item() if hasattr(o, "item") else str(o)
        ).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)

        if parsed.path == "/api/health":
            self._send_json({"ok": True, "time": datetime.now().isoformat()})
            return

        if parsed.path == "/api/scan":
            market = qs.get("market", ["all"])[0]
            interval = qs.get("interval", ["1d"])[0]
            try:
                payload = collect_market_scan(market=market, interval=interval)
                self._send_json(payload)
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=500)
            return

        if parsed.path == "/api/backtest":
            symbol = qs.get("symbol", ["BTCUSDT"])[0].upper()
            strategy = qs.get("strategy", ["all"])[0]
            days = int(qs.get("days", ["730"])[0])
            capital = float(qs.get("capital", ["10000"])[0])
            risk = float(qs.get("risk", ["2.0"])[0]) / 100.0
            try:
                data = fetch_ohlcv(symbol, interval="1d", days=days)
                strats = list(STRATEGIES) if strategy == "all" else [strategy]
                out = []
                for s in strats:
                    res = run_backtest(
                        data,
                        strategy=s,
                        initial_capital=capital,
                        risk_per_trade=risk,
                        save_chart=True,
                    )
                    rel_chart = (
                        "raporlar/" + os.path.basename(res["chart_path"])
                        if res.get("chart_path")
                        else None
                    )
                    res_clean = {k: v for k, v in res.items() if k != "trades"}
                    res_clean["chart_url"] = rel_chart
                    if res_clean["profit_factor"] == float("inf"):
                        res_clean["profit_factor"] = 999.0
                    out.append(res_clean)
                self._send_json({"symbol": symbol, "days": days, "results": out})
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=500)
            return

        if parsed.path == "/api/telegram":
            market = qs.get("market", ["bist"])[0]
            try:
                scan = collect_market_scan(market=market, interval="1d")
                top = [r for r in scan["results"] if r["score"] >= 65][:8]
                if not top:
                    top = scan["results"][:5]
                msg = format_scan_telegram(top, title=f"Piyasa Radar ({market.upper()})")
                ok = send_telegram_message(msg)
                self._send_json({"sent": ok, "count": len(top)})
            except Exception as exc:
                self._send_json({"sent": False, "error": str(exc)}, status=500)
            return

        super().do_GET()


def build_initial_snapshot():
    print("Canlı piyasa verileri (Kripto + BIST + ABD) ve örnek backtestler hazırlanıyor...")
    scan = collect_market_scan(market="all", interval="1d")
    bt_samples = []
    for sym in ("BTCUSDT", "THYAO.IS"):
        try:
            data = fetch_ohlcv(sym, interval="1d", days=730)
            for s in STRATEGIES:
                res = run_backtest(data, strategy=s, initial_capital=10000.0, risk_per_trade=0.02, save_chart=True)
                clean = {k: v for k, v in res.items() if k != "trades"}
                clean["chart_url"] = "raporlar/" + os.path.basename(res["chart_path"])
                if clean["profit_factor"] == float("inf"):
                    clean["profit_factor"] = 999.0
                bt_samples.append(clean)
        except Exception as exc:
            print(f"Backtest uyarı ({sym}): {exc}")

    path = write_snapshot_js(scan, bt_samples)
    print(f"Snapshot hazır: {path} ({scan['count']} varlık, {len(bt_samples)} backtest)")


def start_server(port: int = 8787, open_browser: bool = True):
    server = ThreadingHTTPServer(("127.0.0.1", port), RadarHTTPHandler)
    url = f"http://127.0.0.1:{port}/index.html"
    print(f"Piyasa Radar Web Arayüzü çalışıyor: {url}")
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nSunucu kapatıldı.")
        server.server_close()


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description="Piyasa Radar Web Sunucusu")
    p.add_argument("--snapshot-only", action="store_true", help="Sadece snapshot_data.js üret ve çık")
    p.add_argument("--port", type=int, default=8787)
    p.add_argument("--no-browser", action="store_true")
    a = p.parse_args()

    if a.snapshot_only:
        build_initial_snapshot()
    else:
        if not os.path.exists(SNAPSHOT_FILE):
            build_initial_snapshot()
        start_server(port=a.port, open_browser=not a.no_browser)
