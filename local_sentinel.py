"""
Piyasa Radar - Yerel 30 Dakikalık Arka Plan Nöbetçisi (Windows + GitHub + ntfy)
Yazar: Mesut Tazım

Bilgisayar açıkken her 30 dakikada bir otomatik çalışır:
1. GitHub deposundaki son durumu çeker (git pull).
2. Aktif ETH/TRY pozisyonunu ve 4H/1D fırsatlarını canlı tarar.
3. Kritik seviye veya yeni 85+ sinyal varsa hem Windows masaüstü bildirimi + kısa uyarı sesi
   hem de ntfy telefon bildirimi gönderir.
4. Sonucu yerel log dosyasına (durum/sentinel_log.txt) yazar.
"""

import os
import subprocess
import sys
from datetime import datetime

from config import BASE_DIR, STATE_DIR
from cloud_runner import (
    _load_state,
    _save_state,
    check_active_positions,
)
from data_feed import fetch_ohlcv
from indicators import analyze_asset
from config import WATCHLISTS
from ntfy_notify import send_ntfy

LOG_FILE = os.path.join(STATE_DIR, "sentinel_log.txt")


def _log(msg: str) -> None:
    line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def windows_notify(title: str, message: str) -> None:
    """Windows üzerinde harici kütüphane gerektirmeden masaüstü bildirimi ve kısa bip verir."""
    try:
        import winsound
        winsound.Beep(880, 180)
        winsound.Beep(1175, 220)
    except Exception:
        pass

    safe_title = title.replace("'", "''").replace('"', "")
    safe_msg = message.replace("'", "''").replace('"', "").replace("\n", " | ")[:220]
    ps = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$n = New-Object System.Windows.Forms.NotifyIcon; "
        "$n.Icon = [System.Drawing.SystemIcons]::Information; "
        "$n.Visible = $true; "
        f"$n.ShowBalloonTip(7000, '{safe_title}', '{safe_msg}', [System.Windows.Forms.ToolTipIcon]::Info); "
        "Start-Sleep -Seconds 2; $n.Dispose()"
    )
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
            timeout=12,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception:
        pass


def sync_from_github() -> None:
    try:
        res = subprocess.run(
            ["git", "pull", "--rebase", "--autostash", "origin", "main"],
            cwd=BASE_DIR,
            capture_output=True,
            text=True,
            timeout=25,
        )
        if res.returncode == 0:
            _log("GitHub senkronizasyonu tamamlandı.")
        else:
            _log(f"GitHub senkronizasyon uyarısı: {res.stderr.strip()[:120]}")
    except Exception as exc:
        _log(f"GitHub pull atlandı: {exc}")


def run_once(notify_summary: bool = False) -> None:
    _log("=== Yerel 30 Dakikalık Nöbet Başladı ===")
    sync_from_github()

    state = _load_state()
    pos_alerts = check_active_positions(state)
    for alert in pos_alerts:
        _log(f"POZİSYON UYARISI: {alert}")
        windows_notify("Piyasa Radar — Pozisyon Uyarısı", alert)

    # Kripto 4H güçlü sinyal kontrolü (85+)
    today = datetime.now().strftime("%Y-%m-%d")
    fresh_4h = []
    top_4h = []

    for sym in WATCHLISTS["kripto"]:
        try:
            data = fetch_ohlcv(sym, interval="4h", days=120)
            res = analyze_asset(data)
            top_4h.append(res)
            if res["score"] >= 85:
                key = f"{today}:4H:{sym}"
                if key not in state:
                    fresh_4h.append(res)
                    state[key] = res["score"]
        except Exception:
            continue

    top_4h.sort(key=lambda x: x["score"], reverse=True)
    if top_4h:
        leader = top_4h[0]
        _log(
            f"4H Lider: {leader['symbol']} | Skor: {leader['score']}/100 ({leader['signal']}) | "
            f"Fiyat: {leader['price']:.4g} USDT"
        )

    if fresh_4h:
        lines = [
            f"{r['symbol']}: {r['price']:.4g} USDT (Skor {r['score']} | Stop {r['stop_loss']:.4g} | Hedef {r['take_profit']:.4g})"
            for r in fresh_4h[:4]
        ]
        body = "\n".join(lines)
        send_ntfy("Yeni 4H Kripto Fırsatı (Yerel)", body, priority="high", tags="bell")
        windows_notify("Piyasa Radar — Yeni 4H Fırsat", body)
        _log(f"Yeni 4H fırsat bildirimi gönderildi ({len(fresh_4h)} varlık).")
    elif notify_summary and top_4h:
        leader = top_4h[0]
        summary = f"Nöbet aktif. 4H en güçlü: {leader['symbol']} ({leader['score']}/100, {leader['price']:.4g} USDT)."
        windows_notify("Piyasa Radar — Nöbet Aktif", summary)

    _save_state(state)
    _log("=== Nöbet Döngüsü Tamamlandı ===")


if __name__ == "__main__":
    summary_flag = "--notify-summary" in sys.argv
    run_once(notify_summary=summary_flag)
