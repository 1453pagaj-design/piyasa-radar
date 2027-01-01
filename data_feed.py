"""
Piyasa Radar - Canlı ve Geçmiş Veri Çekme Motoru (Binance + Yahoo Finance)
Yazar: Mesut Tazım
"""

import time
from datetime import datetime, timezone
import numpy as np
import requests

BINANCE_BASES = [
    "https://api.binance.com",
    "https://data-api.binance.vision",
]
YAHOO_BASE = "https://query1.finance.yahoo.com/v8/finance/chart"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}


def is_crypto_symbol(symbol: str) -> bool:
    s = symbol.upper()
    return s.endswith("USDT") or s.endswith("BUSD") or s.endswith("BTC")


def fetch_binance_klines(symbol: str, interval: str = "1d", limit: int = 500) -> dict:
    """
    Binance REST API'den OHLCV verisi çeker.
    limit > 1000 ise otomatik olarak geriye doğru sayfalar (pagination).
    """
    symbol = symbol.upper()
    all_rows = []
    remaining = limit
    end_time = None

    while remaining > 0:
        batch = min(remaining, 1000)
        params = {"symbol": symbol, "interval": interval, "limit": batch}
        if end_time is not None:
            params["endTime"] = end_time

        resp = None
        last_exc = None
        for base_url in BINANCE_BASES:
            try:
                r = requests.get(f"{base_url}/api/v3/klines", params=params, timeout=15)
                if r.status_code == 200:
                    resp = r
                    break
                last_exc = RuntimeError(f"HTTP {r.status_code} ({base_url})")
            except Exception as exc:
                last_exc = exc
        if resp is None:
            raise last_exc or RuntimeError(f"Binance verisi alınamadı: {symbol}")
        rows = resp.json()
        if not rows:
            break

        all_rows = rows + all_rows
        remaining -= len(rows)
        end_time = rows[0][0] - 1
        if len(rows) < batch:
            break
        time.sleep(0.08)

    if not all_rows:
        raise ValueError(f"Binance verisi alınamadı: {symbol}")

    timestamps = np.array([int(r[0]) // 1000 for r in all_rows], dtype=np.int64)
    dates = [
        datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M")
        for ts in timestamps
    ]

    return {
        "symbol": symbol,
        "market": "kripto",
        "currency": "USDT",
        "interval": interval,
        "timestamps": timestamps,
        "dates": dates,
        "open": np.array([float(r[1]) for r in all_rows], dtype=np.float64),
        "high": np.array([float(r[2]) for r in all_rows], dtype=np.float64),
        "low": np.array([float(r[3]) for r in all_rows], dtype=np.float64),
        "close": np.array([float(r[4]) for r in all_rows], dtype=np.float64),
        "volume": np.array([float(r[5]) for r in all_rows], dtype=np.float64),
    }


def fetch_yahoo_ohlcv(symbol: str, range_str: str = "2y", interval: str = "1d") -> dict:
    """
    Yahoo Finance JSON Chart API'den BIST (.IS) ve ABD hisse OHLCV verisi çeker.
    """
    url = f"{YAHOO_BASE}/{symbol}"
    params = {"range": range_str, "interval": interval, "includePrePost": "false"}
    resp = requests.get(url, params=params, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    payload = resp.json()

    result = payload.get("chart", {}).get("result")
    if not result:
        err = payload.get("chart", {}).get("error", {})
        raise ValueError(f"Yahoo Finance hatası ({symbol}): {err}")

    item = result[0]
    meta = item.get("meta", {})
    raw_ts = item.get("timestamp", [])
    quote = item.get("indicators", {}).get("quote", [{}])[0]

    opens = quote.get("open", [])
    highs = quote.get("high", [])
    lows = quote.get("low", [])
    closes = quote.get("close", [])
    volumes = quote.get("volume", [])

    clean_ts, o, h, l, c, v = [], [], [], [], [], []
    for i in range(len(raw_ts)):
        if (
            i < len(closes)
            and closes[i] is not None
            and opens[i] is not None
            and highs[i] is not None
            and lows[i] is not None
        ):
            clean_ts.append(int(raw_ts[i]))
            o.append(float(opens[i]))
            h.append(float(highs[i]))
            l.append(float(lows[i]))
            c.append(float(closes[i]))
            v.append(float(volumes[i] if i < len(volumes) and volumes[i] is not None else 0.0))

    if len(c) < 30:
        raise ValueError(f"Yetersiz veri ({symbol}): {len(c)} bar")

    dates = [
        datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
        for ts in clean_ts
    ]
    market = "bist" if symbol.upper().endswith(".IS") else "abd"
    currency = meta.get("currency", "TRY" if market == "bist" else "USD")

    return {
        "symbol": symbol.upper(),
        "market": market,
        "currency": currency,
        "interval": interval,
        "timestamps": np.array(clean_ts, dtype=np.int64),
        "dates": dates,
        "open": np.array(o, dtype=np.float64),
        "high": np.array(h, dtype=np.float64),
        "low": np.array(l, dtype=np.float64),
        "close": np.array(c, dtype=np.float64),
        "volume": np.array(v, dtype=np.float64),
    }


def fetch_ohlcv(symbol: str, interval: str = "1d", days: int = 400) -> dict:
    """
    Sembole göre otomatik olarak Binance veya Yahoo Finance üzerinden veri çeker.
    """
    if is_crypto_symbol(symbol):
        # Saatlik veya 4 saatlik ise bar sayısını ölçekle
        if interval == "4h":
            limit = min(max(days * 6, 300), 2500)
        elif interval == "1h":
            limit = min(max(days * 24, 300), 2500)
        else:
            limit = max(days, 260)
        return fetch_binance_klines(symbol, interval=interval, limit=limit)
    else:
        if days <= 180:
            range_str = "6mo"
        elif days <= 365:
            range_str = "1y"
        elif days <= 730:
            range_str = "2y"
        else:
            range_str = "5y"
        return fetch_yahoo_ohlcv(symbol, range_str=range_str, interval=interval)
