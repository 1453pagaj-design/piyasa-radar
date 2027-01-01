"""
Piyasa Radar - Teknik İndikatörler ve Çoklu Skorlama Motoru (Saf NumPy)
Yazar: Mesut Tazım
"""

import numpy as np


def sma(values: np.ndarray, period: int) -> np.ndarray:
    out = np.full(len(values), np.nan, dtype=np.float64)
    if len(values) < period:
        return out
    csum = np.cumsum(np.insert(values, 0, 0.0))
    out[period - 1 :] = (csum[period:] - csum[:-period]) / period
    return out


def ema(values: np.ndarray, period: int) -> np.ndarray:
    out = np.full(len(values), np.nan, dtype=np.float64)
    if len(values) < period:
        return out
    alpha = 2.0 / (period + 1.0)
    out[period - 1] = np.mean(values[:period])
    for i in range(period, len(values)):
        out[i] = alpha * values[i] + (1.0 - alpha) * out[i - 1]
    return out


def rsi(close: np.ndarray, period: int = 14) -> np.ndarray:
    out = np.full(len(close), np.nan, dtype=np.float64)
    if len(close) <= period:
        return out
    deltas = np.diff(close)
    gains = np.where(deltas > 0, deltas, 0.0)
    losses = np.where(deltas < 0, -deltas, 0.0)

    avg_gain = np.mean(gains[:period])
    avg_loss = np.mean(losses[:period])

    rs = avg_gain / avg_loss if avg_loss > 1e-12 else 100.0
    out[period] = 100.0 - (100.0 / (1.0 + rs))

    for i in range(period + 1, len(close)):
        avg_gain = (avg_gain * (period - 1) + gains[i - 1]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i - 1]) / period
        if avg_loss <= 1e-12:
            out[i] = 100.0
        else:
            rs = avg_gain / avg_loss
            out[i] = 100.0 - (100.0 / (1.0 + rs))
    return out


def macd(close: np.ndarray, fast: int = 12, slow: int = 26, signal: int = 9):
    ema_fast = ema(close, fast)
    ema_slow = ema(close, slow)
    macd_line = ema_fast - ema_slow
    valid = ~np.isnan(macd_line)
    signal_line = np.full(len(close), np.nan, dtype=np.float64)
    if np.sum(valid) >= signal:
        first_idx = int(np.argmax(valid))
        sig_vals = ema(macd_line[first_idx:], signal)
        signal_line[first_idx:] = sig_vals
    hist = macd_line - signal_line
    return macd_line, signal_line, hist


def atr(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14) -> np.ndarray:
    n = len(close)
    out = np.full(n, np.nan, dtype=np.float64)
    if n <= period:
        return out
    tr = np.zeros(n, dtype=np.float64)
    tr[0] = high[0] - low[0]
    for i in range(1, n):
        tr[i] = max(
            high[i] - low[i],
            abs(high[i] - close[i - 1]),
            abs(low[i] - close[i - 1]),
        )
    out[period] = np.mean(tr[1 : period + 1])
    for i in range(period + 1, n):
        out[i] = (out[i - 1] * (period - 1) + tr[i]) / period
    return out


def bollinger(close: np.ndarray, period: int = 20, std_mult: float = 2.0):
    mid = sma(close, period)
    upper = np.full(len(close), np.nan, dtype=np.float64)
    lower = np.full(len(close), np.nan, dtype=np.float64)
    for i in range(period - 1, len(close)):
        sd = np.std(close[i - period + 1 : i + 1])
        upper[i] = mid[i] + std_mult * sd
        lower[i] = mid[i] - std_mult * sd
    return upper, mid, lower


def donchian(high: np.ndarray, low: np.ndarray, period: int = 20):
    upper = np.full(len(high), np.nan, dtype=np.float64)
    lower = np.full(len(low), np.nan, dtype=np.float64)
    for i in range(period, len(high)):
        upper[i] = np.max(high[i - period : i])
        lower[i] = np.min(low[i - period : i])
    return upper, lower


def analyze_asset(data: dict) -> dict:
    """
    Bir varlık için tüm temel indikatörleri hesaplar, 0-100 teknik puan,
    trend yönü, sinyal etiketi ve ATR tabanlı Stop-Loss / Take-Profit üretir.
    """
    close = data["close"]
    high = data["high"]
    low = data["low"]
    volume = data["volume"]

    ema20 = ema(close, 20)
    ema50 = ema(close, 50)
    ema200 = ema(close, 200)
    rsi14 = rsi(close, 14)
    macd_l, sig_l, hist = macd(close)
    atr14 = atr(high, low, close, 14)
    vol_sma = sma(volume, 20)
    dc_hi, dc_lo = donchian(high, low, 20)

    i = len(close) - 1
    price = float(close[i])
    prev_price = float(close[i - 1]) if i > 0 else price
    chg_1d = ((price - prev_price) / prev_price) * 100.0 if prev_price else 0.0
    chg_7d = ((price - close[i - 7]) / close[i - 7]) * 100.0 if i >= 7 else 0.0

    e20 = float(ema20[i]) if not np.isnan(ema20[i]) else price
    e50 = float(ema50[i]) if not np.isnan(ema50[i]) else price
    e200 = float(ema200[i]) if not np.isnan(ema200[i]) else price
    r14 = float(rsi14[i]) if not np.isnan(rsi14[i]) else 50.0
    h_now = float(hist[i]) if not np.isnan(hist[i]) else 0.0
    h_prev = float(hist[i - 1]) if i > 0 and not np.isnan(hist[i - 1]) else 0.0
    a14 = float(atr14[i]) if not np.isnan(atr14[i]) else price * 0.03
    v_ratio = (
        float(volume[i] / vol_sma[i])
        if not np.isnan(vol_sma[i]) and vol_sma[i] > 0
        else 1.0
    )

    score = 50
    reasons = []

    # 1. Ana Trend (EMA200)
    if price > e200:
        score += 15
        reasons.append("EMA200 üzerinde (Ana yükseliş)")
    else:
        score -= 15
        reasons.append("EMA200 altında (Zayıf ana trend)")

    # 2. Kısa/Orta Trend (EMA20 & EMA50)
    if e20 > e50 and price > e20:
        score += 15
        reasons.append("EMA20 > EMA50 güçlü momentum")
    elif e20 < e50 and price < e20:
        score -= 15
        reasons.append("EMA20 < EMA50 düşüş baskısı")

    # 3. RSI Bölgesi
    if 30 <= r14 <= 45 and price > e200:
        score += 12
        reasons.append(f"Yükseliş trendinde sağlıklı geri çekilme (RSI {r14:.1f})")
    elif 50 <= r14 <= 68:
        score += 8
        reasons.append(f"Pozitif momentum bölgesi (RSI {r14:.1f})")
    elif r14 < 30:
        score += 6
        reasons.append(f"Aşırı satım tepki bölgesi (RSI {r14:.1f})")
    elif r14 > 75:
        score -= 10
        reasons.append(f"Aşırı alım / düzeltme riski (RSI {r14:.1f})")

    # 4. MACD Momentum
    if h_now > 0 and h_now > h_prev:
        score += 10
        reasons.append("MACD histogram pozitif ve güçleniyor")
    elif h_now < 0 and h_now < h_prev:
        score -= 10
        reasons.append("MACD momentum negatif")

    # 5. Donchian Kırılım & Hacim Onayı
    if not np.isnan(dc_hi[i]) and price > dc_hi[i]:
        if v_ratio >= 1.2:
            score += 12
            reasons.append(f"20-bar kırılımı + hacim onayı ({v_ratio:.2f}x)")
        else:
            score += 6
            reasons.append("20-bar direnç kırılımı")

    score = int(max(0, min(100, score)))

    if score >= 78:
        signal = "GÜÇLÜ AL"
    elif score >= 65:
        signal = "AL / İZLE"
    elif score <= 25:
        signal = "GÜÇLÜ SAT / UZAK DUR"
    elif score <= 38:
        signal = "ZAYIF"
    else:
        signal = "NÖTR"

    # ATR tabanlı dinamik Stop-Loss (1.8 ATR) ve Take-Profit (3.6 ATR -> 1:2 RR)
    stop_loss = max(price - 1.8 * a14, 0.0)
    take_profit = price + 3.6 * a14
    stop_pct = ((price - stop_loss) / price) * 100.0 if price > 0 else 0.0

    return {
        "symbol": data["symbol"],
        "market": data["market"],
        "currency": data["currency"],
        "date": data["dates"][i],
        "price": price,
        "chg_1d": chg_1d,
        "chg_7d": chg_7d,
        "rsi14": r14,
        "ema20": e20,
        "ema50": e50,
        "ema200": e200,
        "atr14": a14,
        "vol_ratio": v_ratio,
        "score": score,
        "signal": signal,
        "stop_loss": stop_loss,
        "take_profit": take_profit,
        "stop_pct": stop_pct,
        "reasons": reasons,
    }
