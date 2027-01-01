"""
Piyasa Radar - Yapılandırma ve İzleme Listeleri
Yazar: Mesut Tazım
"""

import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REPORTS_DIR = os.path.join(BASE_DIR, "raporlar")
STATE_DIR = os.path.join(BASE_DIR, "durum")

os.makedirs(REPORTS_DIR, exist_ok=True)
os.makedirs(STATE_DIR, exist_ok=True)

# Bildirim Ayarları (Ortam değişkeni veya ntfy.sh kanalı)
TELEGRAM_BOT_TOKEN = os.environ.get("PIYASA_TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("PIYASA_TELEGRAM_CHAT_ID", "")
NTFY_TOPIC = os.environ.get("PIYASA_NTFY_TOPIC", "mesut-piyasa-radar-7419")

# Aktif Gerçek Pozisyon Takibi (Binance TR)
ACTIVE_POSITIONS = [
    {
        "symbol_binance": "ETHUSDT",
        "usdt_try_symbol": "USDTTRY",
        "pair_label": "ETH/TRY",
        "quantity": 0.00459080,
        "entry_try": 83750.0,
        "stop_try": 81150.0,
        "breakeven_trigger_try": 86500.0,
        "target_try": 88700.0,
    },
    {
        "symbol_binance": "AAVEUSDT",
        "usdt_try_symbol": "USDTTRY",
        "pair_label": "AAVE/TRY",
        "quantity": 0.02295400,
        "entry_try": 4956.0,
        "stop_try": 4720.0,
        "breakeven_trigger_try": 5110.0,
        "target_try": 5400.0,
    },
]

# Varsayılan İzleme Listeleri
WATCHLISTS = {
    "kripto": [
        "BTCUSDT",
        "ETHUSDT",
        "SOLUSDT",
        "BNBUSDT",
        "XRPUSDT",
        "AVAXUSDT",
        "LINKUSDT",
        "SUIUSDT",
        "ADAUSDT",
        "DOGEUSDT",
        "AAVEUSDT",
        "RENDERUSDT",
    ],
    "bist": [
        "THYAO.IS",
        "ASELS.IS",
        "GARAN.IS",
        "TUPRS.IS",
        "BIMAS.IS",
        "KCHOL.IS",
        "SAHOL.IS",
        "AKBNK.IS",
        "EREGL.IS",
        "SISE.IS",
        "YKBNK.IS",
        "FROTO.IS",
        "PGSUS.IS",
        "TCELL.IS",
        "MGROS.IS",
    ],
    "abd": [
        "NVDA",
        "AAPL",
        "MSFT",
        "AMZN",
        "META",
        "GOOGL",
        "TSLA",
        "AMD",
        "SPY",
        "QQQ",
    ],
}

# Varsayılan Risk ve Maliyet Parametreleri
DEFAULT_COMMISSION_CRYPTO = 0.0010   # %0.10 Binance spot
DEFAULT_COMMISSION_STOCK = 0.0020    # %0.20 BIST/Hisse
DEFAULT_SLIPPAGE = 0.0005            # %0.05 kayma
DEFAULT_RISK_PER_TRADE = 0.015       # İşlem başı %1.5 kasa riski
