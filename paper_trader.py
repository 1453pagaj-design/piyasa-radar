"""
Piyasa Radar - Risk Hesaplama ve Sanal Kasa (Paper Trading) Modülü
Yazar: Mesut Tazım
"""

import json
import os
from datetime import datetime
from config import STATE_DIR
from data_feed import fetch_ohlcv

PAPER_FILE = os.path.join(STATE_DIR, "paper_portfolio.json")


def calculate_position_size(
    capital: float,
    risk_pct: float,
    entry_price: float,
    stop_loss: float,
    take_profit: float = None,
) -> dict:
    """
    Sabit yüzde riskine göre pozisyon büyüklüğü, maksimum kayıp ve Risk/Ödül oranı hesaplar.
    """
    if entry_price <= 0 or stop_loss <= 0:
        raise ValueError("Giriş ve stop fiyatları 0'dan büyük olmalıdır.")
    if stop_loss >= entry_price:
        raise ValueError("Long pozisyonda Stop-Loss, giriş fiyatından düşük olmalıdır.")

    risk_amount = capital * (risk_pct / 100.0)
    stop_distance = entry_price - stop_loss
    stop_pct = (stop_distance / entry_price) * 100.0

    raw_qty = risk_amount / stop_distance
    max_affordable_qty = capital / entry_price
    qty = min(raw_qty, max_affordable_qty)
    position_value = qty * entry_price
    actual_risk = qty * stop_distance
    actual_risk_pct = (actual_risk / capital) * 100.0

    if take_profit is None:
        take_profit = entry_price + 2.0 * stop_distance

    reward_per_unit = max(take_profit - entry_price, 0.0)
    rr_ratio = reward_per_unit / stop_distance if stop_distance > 0 else 0.0
    potential_profit = qty * reward_per_unit

    return {
        "capital": capital,
        "target_risk_pct": risk_pct,
        "actual_risk_pct": actual_risk_pct,
        "actual_risk_amount": actual_risk,
        "entry_price": entry_price,
        "stop_loss": stop_loss,
        "stop_pct": stop_pct,
        "take_profit": take_profit,
        "rr_ratio": rr_ratio,
        "quantity": qty,
        "position_value": position_value,
        "capital_usage_pct": (position_value / capital) * 100.0,
        "potential_profit": potential_profit,
    }


def _load_paper() -> dict:
    if not os.path.exists(PAPER_FILE):
        return {
            "initial_capital": 10000.0,
            "cash": 10000.0,
            "positions": [],
            "closed_trades": [],
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        }
    with open(PAPER_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def _save_paper(state: dict) -> None:
    state["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    with open(PAPER_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)


def reset_paper(capital: float = 10000.0) -> dict:
    state = {
        "initial_capital": float(capital),
        "cash": float(capital),
        "positions": [],
        "closed_trades": [],
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    _save_paper(state)
    return state


def open_paper_trade(symbol: str, risk_pct: float = 1.5, stop_loss: float = None, take_profit: float = None) -> dict:
    state = _load_paper()
    data = fetch_ohlcv(symbol, interval="1d", days=60)
    price = float(data["close"][-1])

    if stop_loss is None:
        stop_loss = price * 0.95
    if take_profit is None:
        take_profit = price + 2.0 * (price - stop_loss)

    calc = calculate_position_size(state["cash"], risk_pct, price, stop_loss, take_profit)
    if calc["position_value"] <= 0 or calc["position_value"] > state["cash"]:
        raise ValueError("Yetersiz sanal nakit.")

    state["cash"] -= calc["position_value"]
    pos = {
        "id": len(state["positions"]) + len(state["closed_trades"]) + 1,
        "symbol": symbol.upper(),
        "entry_price": price,
        "quantity": calc["quantity"],
        "cost": calc["position_value"],
        "stop_loss": stop_loss,
        "take_profit": take_profit,
        "opened_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    state["positions"].append(pos)
    _save_paper(state)
    return pos


def check_paper_status() -> dict:
    state = _load_paper()
    total_pos_value = 0.0
    enriched = []
    for p in state["positions"]:
        try:
            data = fetch_ohlcv(p["symbol"], interval="1d", days=15)
            cur = float(data["close"][-1])
        except Exception:
            cur = p["entry_price"]
        val = cur * p["quantity"]
        pnl = val - p["cost"]
        pnl_pct = (pnl / p["cost"]) * 100.0 if p["cost"] > 0 else 0.0
        total_pos_value += val
        enriched.append({**p, "current_price": cur, "current_value": val, "pnl": pnl, "pnl_pct": pnl_pct})

    total_equity = state["cash"] + total_pos_value
    total_pnl_pct = ((total_equity - state["initial_capital"]) / state["initial_capital"]) * 100.0
    return {
        "initial_capital": state["initial_capital"],
        "cash": state["cash"],
        "positions_value": total_pos_value,
        "total_equity": total_equity,
        "total_pnl_pct": total_pnl_pct,
        "positions": enriched,
        "closed_count": len(state["closed_trades"]),
    }
