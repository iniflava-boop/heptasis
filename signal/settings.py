"""
config/settings.py — v2
Tambahan: ENTRY_TIMEFRAME (1h atau 30m)
"""

import os
from dataclasses import dataclass, field
from dotenv import load_dotenv

load_dotenv()


def _require(key: str) -> str:
    val = os.getenv(key, "").strip()
    if not val:
        raise RuntimeError(f"[CONFIG] Required env var missing: {key}")
    return val


def _optional(key: str, default: str = "") -> str:
    return os.getenv(key, default).strip()


@dataclass(frozen=True)
class Settings:
    # Telegram
    telegram_token:  str = field(default_factory=lambda: _require("TELEGRAM_BOT_TOKEN"))
    telegram_chat_id: str = field(default_factory=lambda: _require("TELEGRAM_CHAT_ID"))

    # OpenRouter
    openrouter_key:   str = field(default_factory=lambda: _require("OPENROUTER_API_KEY"))
    openrouter_model: str = field(default_factory=lambda: _optional("OPENROUTER_MODEL", "deepseek/deepseek-r1:free"))

    # News (opsional)
    cryptopanic_token: str = field(default_factory=lambda: _optional("CRYPTOPANIC_TOKEN"))
    news_api_key:      str = field(default_factory=lambda: _optional("NEWS_API_KEY"))

    # Jadwal
    briefing_hour: int = field(default_factory=lambda: int(_optional("BRIEFING_HOUR", "7")))
    recap_hour:    int = field(default_factory=lambda: int(_optional("RECAP_HOUR", "21")))

    # Signal
    entry_timeframe:    str   = field(default_factory=lambda: _optional("ENTRY_TIMEFRAME", "1h"))
    min_rr_ratio:       float = field(default_factory=lambda: float(_optional("MIN_RR_RATIO", "2.0")))
    max_signals_per_day: int  = field(default_factory=lambda: int(_optional("MAX_SIGNALS_PER_DAY", "5")))
    min_confidence:     float = field(default_factory=lambda: float(_optional("MIN_CONFIDENCE_SCORE", "60")))

    # Watchlist
    watchlist: list = field(default_factory=lambda: [
        s.strip() for s in _optional("WATCHLIST", "BTCUSDT,ETHUSDT,BNBUSDT,SOLUSDT").split(",")
    ])

    # Logging
    log_level: str = field(default_factory=lambda: _optional("LOG_LEVEL", "INFO"))


settings = Settings()
