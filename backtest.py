"""
Piyasa Radar - Gerçekçi Backtest Motoru (Komisyon + Kayma + ATR Stop + Grafik)
Yazar: Mesut Tazım
"""

import os
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from config import (
    REPORTS_DIR,
    DEFAULT_COMMISSION_CRYPTO,
    DEFAULT_COMMISSION_STOCK,
    DEFAULT_SLIPPAGE,
)
from indicators import ema, rsi, atr, donchian, sma


STRATEGIES = ("ema_trend", "breakout", "rsi_pullback")


def run_backtest(
    data: dict,
    strategy: str = "ema_trend",
    initial_capital: float = 10000.0,
    risk_per_trade: float = 0.02,
    commission: float = None,
    slippage: float = DEFAULT_SLIPPAGE,
    save_chart: bool = True,
) -> dict:
    """
    Long-only spot strateji backtest motoru.
    - Komisyon ve slippage (kayma) giriş/çıkışta kesilir.
    - Pozisyon büyüklüğü kasa riskine (%risk_per_trade) ve ATR stop mesafesine göre belirlenir,
      kaldıraç kullanılmaz (max %100 nakit).
    """
    if strategy not in STRATEGIES:
        raise ValueError(f"Bilinmeyen strateji: {strategy}. Seçenekler: {STRATEGIES}")

    close = data["close"]
    high = data["high"]
    low = data["low"]
    volume = data["volume"]
    dates = data["dates"]
    n = len(close)

    if n < 220:
        raise ValueError(f"Backtest için en az 220 bar gerekli (mevcut: {n}).")

    if commission is None:
        commission = (
            DEFAULT_COMMISSION_CRYPTO
            if data["market"] == "kripto"
            else DEFAULT_COMMISSION_STOCK
        )

    ema20 = ema(close, 20)
    ema50 = ema(close, 50)
    ema200 = ema(close, 200)
    rsi14 = rsi(close, 14)
    atr14 = atr(high, low, close, 14)
    dc_hi, dc_lo = donchian(high, low, 20)
    vol_sma = sma(volume, 20)

    cash = float(initial_capital)
    qty = 0.0
    entry_price = 0.0
    entry_date = ""
    stop_price = 0.0
    target_price = 0.0
    peak_price = 0.0

    equity = np.full(n, initial_capital, dtype=np.float64)
    trades = []

    start_idx = 205
    for i in range(start_idx, n):
        c = close[i]
        h = high[i]
        l = low[i]
        a = atr14[i] if not np.isnan(atr14[i]) else c * 0.03

        if qty > 0.0:
            peak_price = max(peak_price, h)
            # Trailing stop güncelle (ema_trend ve breakout için)
            if strategy in ("ema_trend", "breakout"):
                trail = peak_price - 2.2 * a
                if trail > stop_price:
                    stop_price = trail

            exit_reason = None
            exit_exec = None

            # Stop-loss kontrolü
            if l <= stop_price:
                exit_reason = "STOP"
                exit_exec = stop_price * (1.0 - slippage)
            # Take-profit kontrolü (rsi_pullback)
            elif target_price > 0 and h >= target_price:
                exit_reason = "HEDEF"
                exit_exec = target_price * (1.0 - slippage)
            # Sinyal çıkışı
            elif strategy == "ema_trend" and ema20[i] < ema50[i]:
                exit_reason = "TREND_BITTI"
                exit_exec = c * (1.0 - slippage)
            elif strategy == "breakout" and not np.isnan(dc_lo[i]) and c < dc_lo[i]:
                exit_reason = "KANAL_ALTI"
                exit_exec = c * (1.0 - slippage)
            elif strategy == "rsi_pullback" and rsi14[i] >= 68:
                exit_reason = "RSI_HEDEF"
                exit_exec = c * (1.0 - slippage)

            if exit_reason is not None:
                gross = qty * exit_exec
                fee = gross * commission
                net_proceeds = gross - fee
                cost_basis = qty * entry_price
                pnl = net_proceeds - cost_basis
                pnl_pct = (pnl / cost_basis) * 100.0 if cost_basis > 0 else 0.0
                cash += net_proceeds
                trades.append(
                    {
                        "entry_date": entry_date,
                        "exit_date": dates[i],
                        "entry": entry_price,
                        "exit": exit_exec,
                        "pnl": pnl,
                        "pnl_pct": pnl_pct,
                        "reason": exit_reason,
                    }
                )
                qty = 0.0
                entry_price = 0.0
                stop_price = 0.0
                target_price = 0.0
                peak_price = 0.0

        # Pozisyon yoksa giriş koşulu kontrol et
        if qty == 0.0:
            enter = False
            init_stop = c - 2.0 * a
            init_target = 0.0

            if strategy == "ema_trend":
                if (
                    c > ema200[i]
                    and ema20[i] > ema50[i]
                    and ema20[i - 1] <= ema50[i - 1]
                ):
                    enter = True
                    init_stop = c - 2.2 * a
            elif strategy == "breakout":
                v_ok = (
                    not np.isnan(vol_sma[i])
                    and vol_sma[i] > 0
                    and volume[i] >= 1.15 * vol_sma[i]
                )
                if c > ema200[i] and not np.isnan(dc_hi[i]) and c > dc_hi[i] and v_ok:
                    enter = True
                    init_stop = c - 2.0 * a
            elif strategy == "rsi_pullback":
                if c > ema200[i] and rsi14[i - 1] < 38 and rsi14[i] >= 38:
                    enter = True
                    init_stop = c - 1.8 * a
                    init_target = c + 3.6 * a

            if enter and init_stop < c:
                exec_price = c * (1.0 + slippage)
                risk_amount = cash * risk_per_trade
                stop_dist = exec_price - init_stop
                desired_qty = risk_amount / stop_dist if stop_dist > 0 else 0.0
                max_qty = cash / (exec_price * (1.0 + commission))
                buy_qty = min(desired_qty, max_qty)

                if buy_qty > 0:
                    cost = buy_qty * exec_price
                    fee = cost * commission
                    cash -= cost + fee
                    qty = buy_qty
                    entry_price = exec_price
                    entry_date = dates[i]
                    stop_price = init_stop
                    target_price = init_target
                    peak_price = h

        equity[i] = cash + qty * c

    # Son barda açık pozisyon varsa mark-to-market değerle
    final_equity = float(equity[-1])
    total_return_pct = ((final_equity - initial_capital) / initial_capital) * 100.0
    bh_return_pct = ((close[-1] - close[start_idx]) / close[start_idx]) * 100.0

    # Maksimum düşüş (Max Drawdown)
    eq_slice = equity[start_idx:]
    running_max = np.maximum.accumulate(eq_slice)
    drawdowns = (eq_slice - running_max) / running_max
    max_dd_pct = float(np.min(drawdowns) * 100.0)

    # Sharpe Oranı (günlük bazda yaklaşık)
    eq_returns = np.diff(eq_slice) / eq_slice[:-1]
    sharpe = (
        float((np.mean(eq_returns) / np.std(eq_returns)) * np.sqrt(252))
        if len(eq_returns) > 2 and np.std(eq_returns) > 1e-12
        else 0.0
    )

    wins = [t for t in trades if t["pnl"] > 0]
    losses = [t for t in trades if t["pnl"] <= 0]
    win_rate = (len(wins) / len(trades) * 100.0) if trades else 0.0
    gross_profit = sum(t["pnl"] for t in wins)
    gross_loss = abs(sum(t["pnl"] for t in losses))
    profit_factor = (
        gross_profit / gross_loss
        if gross_loss > 1e-9
        else (float("inf") if gross_profit > 0 else 0.0)
    )

    chart_path = None
    if save_chart:
        chart_path = _save_equity_chart(
            symbol=data["symbol"],
            strategy=strategy,
            dates=dates[start_idx:],
            equity=eq_slice,
            buy_hold=initial_capital * (close[start_idx:] / close[start_idx]),
            drawdowns=drawdowns * 100.0,
        )

    return {
        "symbol": data["symbol"],
        "market": data["market"],
        "currency": data["currency"],
        "strategy": strategy,
        "period": f"{dates[start_idx]} -> {dates[-1]}",
        "bars_tested": n - start_idx,
        "initial_capital": initial_capital,
        "final_equity": final_equity,
        "total_return_pct": total_return_pct,
        "buy_hold_return_pct": bh_return_pct,
        "max_drawdown_pct": max_dd_pct,
        "sharpe": sharpe,
        "num_trades": len(trades),
        "win_rate_pct": win_rate,
        "profit_factor": profit_factor,
        "open_position": bool(qty > 0.0),
        "trades": trades,
        "chart_path": chart_path,
    }


def _save_equity_chart(symbol, strategy, dates, equity, buy_hold, drawdowns) -> str:
    safe_sym = symbol.replace(".", "_")
    filename = f"backtest_{safe_sym}_{strategy}.png"
    out_path = os.path.join(REPORTS_DIR, filename)

    fig, (ax1, ax2) = plt.subplots(
        2, 1, figsize=(11, 6.5), gridspec_kw={"height_ratios": [3, 1]}, sharex=True
    )
    x = np.arange(len(equity))

    ax1.plot(x, equity, label=f"Strateji ({strategy})", color="#1B6CA8", linewidth=2.0)
    ax1.plot(x, buy_hold, label="Al ve Tut (Buy & Hold)", color="#888888", linestyle="--", linewidth=1.3)
    ax1.set_title(f"{symbol} — {strategy.upper()} Backtest Performansı (Mesut Tazım)", fontsize=12, fontweight="bold")
    ax1.set_ylabel("Portföy Değeri")
    ax1.grid(True, alpha=0.25)
    ax1.legend(loc="upper left")

    ax2.fill_between(x, drawdowns, 0, color="#C0392B", alpha=0.35)
    ax2.plot(x, drawdowns, color="#C0392B", linewidth=1.0)
    ax2.set_ylabel("Düşüş (%)")
    ax2.set_xlabel("Bar İndeksi")
    ax2.grid(True, alpha=0.25)

    step = max(1, len(dates) // 6)
    ticks = list(range(0, len(dates), step))
    ax2.set_xticks(ticks)
    ax2.set_xticklabels([dates[t][:10] for t in ticks], rotation=20, ha="right", fontsize=8)

    plt.tight_layout()
    plt.savefig(out_path, dpi=140)
    plt.close(fig)
    return out_path
