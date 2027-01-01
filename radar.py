"""
Piyasa Radar - Kripto, BIST ve ABD Hisse Tarama, Backtest ve Risk Yönetimi Merkezi
Yazar: Mesut Tazım
"""

import argparse
import sys
import time
from datetime import datetime

from config import WATCHLISTS
from data_feed import fetch_ohlcv
from indicators import analyze_asset
from backtest import run_backtest, STRATEGIES
from paper_trader import (
    calculate_position_size,
    reset_paper,
    open_paper_trade,
    check_paper_status,
)
from telegram_notify import (
    send_telegram_message,
    format_scan_telegram,
    notify_new_signals,
)


def _fmt_price(val: float) -> str:
    if val >= 1000:
        return f"{val:,.2f}"
    if val >= 10:
        return f"{val:.2f}"
    if val >= 1:
        return f"{val:.3f}"
    return f"{val:.5f}"


def cmd_scan(args):
    if args.symbols:
        symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    elif args.market == "all":
        symbols = WATCHLISTS["kripto"] + WATCHLISTS["bist"] + WATCHLISTS["abd"]
    else:
        symbols = WATCHLISTS[args.market]

    print(f"\n=== PİYASA RADAR TARAMASI ({args.market.upper()} | Aralık: {args.interval}) ===")
    print(f"Taranan varlık sayısı: {len(symbols)} | Saat: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n")

    results = []
    errors = []

    for sym in symbols:
        try:
            data = fetch_ohlcv(sym, interval=args.interval, days=320)
            res = analyze_asset(data)
            results.append(res)
        except Exception as exc:
            errors.append((sym, str(exc)))

    results.sort(key=lambda x: x["score"], reverse=True)

    header = f"{'SEMBOL':<12} {'PİYASA':<7} {'FİYAT':>12} {'1G%':>7} {'7G%':>7} {'RSI':>6} {'SKOR':>5}  {'SİNYAL':<14} {'STOP':>11} {'HEDEF':>11}"
    print(header)
    print("-" * len(header))
    for r in results:
        print(
            f"{r['symbol']:<12} {r['market']:<7} {_fmt_price(r['price']):>12} "
            f"{r['chg_1d']:>+6.2f}% {r['chg_7d']:>+6.2f}% {r['rsi14']:>6.1f} "
            f"{r['score']:>5d}  {r['signal']:<14} {_fmt_price(r['stop_loss']):>11} {_fmt_price(r['take_profit']):>11}"
        )

    top = [r for r in results if r["score"] >= args.min_score]
    print(f"\n--- Öne Çıkan Fırsatlar (Skor >= {args.min_score}) ---")
    if not top:
        print("Şu an belirlenen eşik üzerinde güçlü fırsat yok. Nakitte sabır da pozisyondur.")
    else:
        for r in top[:8]:
            print(
                f"* {r['symbol']} ({r['score']}/100 - {r['signal']}): "
                f"Fiyat {_fmt_price(r['price'])} {r['currency']} | "
                f"Stop {_fmt_price(r['stop_loss'])} (-%{r['stop_pct']:.1f}) | "
                f"Hedef {_fmt_price(r['take_profit'])}"
            )
            print(f"  Gerekçe: {' ; '.join(r['reasons'])}")

    if errors:
        print(f"\nUyarı: {len(errors)} sembolde veri alınamadı: {[e[0] for e in errors]}")

    if args.telegram:
        to_send = top[:8] if top else results[:5]
        msg = format_scan_telegram(to_send, title=f"Piyasa Radar ({args.market.upper()})")
        ok = send_telegram_message(msg)
        print(f"\nTelegram bildirimi: {'GÖNDERİLDİ' if ok else 'BAŞARISIZ'}")


def cmd_backtest(args):
    strategies = list(STRATEGIES) if args.strategy == "all" else [args.strategy]
    print(f"\n=== BACKTEST RAPORU: {args.symbol.upper()} ({args.interval}, {args.days} gün) ===")
    data = fetch_ohlcv(args.symbol, interval=args.interval, days=args.days)

    for strat in strategies:
        res = run_backtest(
            data,
            strategy=strat,
            initial_capital=args.capital,
            risk_per_trade=args.risk / 100.0,
            save_chart=not args.no_chart,
        )
        pf_str = f"{res['profit_factor']:.2f}" if res["profit_factor"] != float("inf") else "INF"
        print(f"\nStrateji            : {res['strategy'].upper()}")
        print(f"Test Aralığı        : {res['period']} ({res['bars_tested']} bar)")
        print(f"Başlangıç -> Bitiş  : {res['initial_capital']:,.2f} -> {res['final_equity']:,.2f} {res['currency']}")
        print(f"Strateji Getirisi   : {res['total_return_pct']:+.2f}%  (Buy & Hold: {res['buy_hold_return_pct']:+.2f}%)")
        print(f"Maksimum Düşüş (DD) : {res['max_drawdown_pct']:.2f}%")
        print(f"İşlem Sayısı        : {res['num_trades']} | Kazanma Oranı: %{res['win_rate_pct']:.1f} | Profit Factor: {pf_str}")
        print(f"Sharpe Oranı        : {res['sharpe']:.2f} | Açık Pozisyon: {'EVET' if res['open_position'] else 'HAYIR'}")
        if res["chart_path"]:
            print(f"Grafik Kaydedildi   : {res['chart_path']}")


def cmd_risk(args):
    calc = calculate_position_size(
        capital=args.capital,
        risk_pct=args.risk,
        entry_price=args.entry,
        stop_loss=args.stop,
        take_profit=args.target,
    )
    print("\n=== POZİSYON BÜYÜKLÜĞÜ VE RİSK HESABI ===")
    print(f"Toplam Kasa          : {calc['capital']:,.2f}")
    print(f"Giriş / Stop / Hedef : {calc['entry_price']} / {calc['stop_loss']} (-%{calc['stop_pct']:.2f}) / {calc['take_profit']}")
    print(f"Risk / Ödül (R:R)    : 1 : {calc['rr_ratio']:.2f}")
    print(f"Alınacak Adet/Lot    : {calc['quantity']:.6g}")
    print(f"Pozisyon Tutarı      : {calc['position_value']:,.2f} (Kasa kullanımı: %{calc['capital_usage_pct']:.1f})")
    print(f"Stop Olursa Kayıp    : -{calc['actual_risk_amount']:,.2f} (-%{calc['actual_risk_pct']:.2f})")
    print(f"Hedef Gelirse Kâr    : +{calc['potential_profit']:,.2f}")


def cmd_watch(args):
    symbols = WATCHLISTS[args.market] if args.market != "all" else (WATCHLISTS["kripto"] + WATCHLISTS["bist"])
    print(f"\n=== CANLI İZLEME BAŞLADI ({args.market.upper()} | Her {args.interval_min} dk | Eşik >= {args.min_score}) ===")
    print("Durdurmak için CTRL+C\n")
    while True:
        try:
            results = []
            for sym in symbols:
                try:
                    data = fetch_ohlcv(sym, interval=args.timeframe, days=320)
                    results.append(analyze_asset(data))
                except Exception:
                    continue
            results.sort(key=lambda x: x["score"], reverse=True)
            top = [r for r in results if r["score"] >= args.min_score]
            now_str = datetime.now().strftime("%H:%M:%S")
            print(f"[{now_str}] Tarama tamamlandı. Eşik üstü ({args.min_score}+): {len(top)} varlık.")
            for r in top[:5]:
                print(f"   -> {r['symbol']} | Skor: {r['score']} | Fiyat: {_fmt_price(r['price'])} | {r['signal']}")
            if args.telegram and top:
                sent_count = notify_new_signals(top, min_score=args.min_score)
                if sent_count:
                    print(f"   [Telegram] {sent_count} yeni sinyal gönderildi.")
        except KeyboardInterrupt:
            print("\nİzleme kullanıcı tarafından durduruldu.")
            break
        except Exception as exc:
            print(f"Döngü hatası: {exc}")
        time.sleep(args.interval_min * 60)


def cmd_paper(args):
    if args.action == "reset":
        st = reset_paper(args.capital)
        print(f"Sanal kasa sıfırlandı: {st['initial_capital']:,.2f}")
    elif args.action == "buy":
        if not args.symbol:
            print("Hata: --symbol zorunlu.")
            sys.exit(1)
        pos = open_paper_trade(args.symbol, risk_pct=args.risk, stop_loss=args.stop, take_profit=args.target)
        print(f"Sanal pozisyon açıldı: {pos['symbol']} | Fiyat: {pos['entry_price']} | Adet: {pos['quantity']:.5g} | Stop: {pos['stop_loss']}")
    else:
        st = check_paper_status()
        print("\n=== SANAL KASA (PAPER TRADING) DURUMU ===")
        print(f"Başlangıç : {st['initial_capital']:,.2f}")
        print(f"Nakit     : {st['cash']:,.2f}")
        print(f"Pozisyon  : {st['positions_value']:,.2f}")
        print(f"Toplam    : {st['total_equity']:,.2f} ({st['total_pnl_pct']:+.2f}%)")
        if st["positions"]:
            print("\nAçık Pozisyonlar:")
            for p in st["positions"]:
                print(f"  - {p['symbol']}: Giriş {p['entry_price']:.4g} -> Güncel {p['current_price']:.4g} | K/Z: {p['pnl']:+.2f} ({p['pnl_pct']:+.2f}%)")


def build_parser():
    p = argparse.ArgumentParser(description="Piyasa Radar — Kripto, BIST & ABD Analiz ve Backtest Sistemi")
    sub = p.add_subparsers(dest="command", required=True)

    s_scan = sub.add_parser("scan", help="Piyasayı tara ve en güçlü fırsatları listele")
    s_scan.add_argument("--market", choices=["kripto", "bist", "abd", "all"], default="kripto")
    s_scan.add_argument("--symbols", help="Virgülle ayrılmış özel semboller (ör: BTCUSDT,THYAO.IS,NVDA)")
    s_scan.add_argument("--interval", default="1d", help="Zaman dilimi: 1d, 4h, 1h")
    s_scan.add_argument("--min-score", type=int, default=65, help="Öne çıkarma skor eşiği (0-100)")
    s_scan.add_argument("--telegram", action="store_true", help="Sonuçları Telegram botuna gönder")
    s_scan.set_defaults(func=cmd_scan)

    s_bt = sub.add_parser("backtest", help="Geçmiş veride gerçekçi strateji testi yap")
    s_bt.add_argument("--symbol", required=True, help="Örn: BTCUSDT, ETHUSDT, THYAO.IS, ASELS.IS, NVDA")
    s_bt.add_argument("--strategy", choices=list(STRATEGIES) + ["all"], default="all")
    s_bt.add_argument("--interval", default="1d")
    s_bt.add_argument("--days", type=int, default=730, help="Geriye dönük gün sayısı")
    s_bt.add_argument("--capital", type=float, default=10000.0)
    s_bt.add_argument("--risk", type=float, default=2.0, help="İşlem başı kasa riski (yüzde)")
    s_bt.add_argument("--no-chart", action="store_true")
    s_bt.set_defaults(func=cmd_backtest)

    s_risk = sub.add_parser("risk", help="Pozisyon büyüklüğü ve R:R hesapla")
    s_risk.add_argument("--capital", type=float, required=True)
    s_risk.add_argument("--risk", type=float, default=1.5)
    s_risk.add_argument("--entry", type=float, required=True)
    s_risk.add_argument("--stop", type=float, required=True)
    s_risk.add_argument("--target", type=float, default=None)
    s_risk.set_defaults(func=cmd_risk)

    s_watch = sub.add_parser("watch", help="Sürekli tarama ve yeni sinyallerde Telegram alarmı")
    s_watch.add_argument("--market", choices=["kripto", "bist", "abd", "all"], default="kripto")
    s_watch.add_argument("--timeframe", default="4h")
    s_watch.add_argument("--interval-min", type=int, default=30)
    s_watch.add_argument("--min-score", type=int, default=75)
    s_watch.add_argument("--telegram", action="store_true")
    s_watch.set_defaults(func=cmd_watch)

    s_paper = sub.add_parser("paper", help="Sanal kasa (Paper Trading) yönetimi")
    s_paper.add_argument("action", choices=["status", "reset", "buy"])
    s_paper.add_argument("--capital", type=float, default=10000.0)
    s_paper.add_argument("--symbol", default=None)
    s_paper.add_argument("--risk", type=float, default=1.5)
    s_paper.add_argument("--stop", type=float, default=None)
    s_paper.add_argument("--target", type=float, default=None)
    s_paper.set_defaults(func=cmd_paper)

    return p


if __name__ == "__main__":
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)
