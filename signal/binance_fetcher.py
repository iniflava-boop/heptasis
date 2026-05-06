"""
data/binance_fetcher.py — v2
FIX: get_klines() request limit+1, kembalikan df tanpa candle terakhir
     (candle terakhir = belum close, data masih berubah)
"""

import httpx
import asyncio
import pandas as pd
from datetime import datetime
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from utils.logger import log

BASE  = "https://fapi.binance.com"
ALTME = "https://api.alternative.me"


def _retry_dec():
    return retry(
        retry=retry_if_exception_type((httpx.HTTPError, httpx.TimeoutException)),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        reraise=True,
    )


@_retry_dec()
async def get_klines(symbol: str, interval: str = "1h", limit: int = 200) -> pd.DataFrame:
    """
    Fetch OHLCV dari Binance Futures.
    
    FIX: request limit+1 candle, lalu drop candle terakhir.
    Candle terakhir dari Binance selalu candle yang SEDANG BERJALAN
    (belum close) — jika dipakai untuk TA, semua indikator tidak akurat.
    """
    url = f"{BASE}/fapi/v1/klines"
    params = {"symbol": symbol, "interval": interval, "limit": limit + 1}

    async with httpx.AsyncClient(timeout=15) as c:
        r = await c.get(url, params=params)
        r.raise_for_status()

    df = pd.DataFrame(r.json(), columns=[
        "open_time","open","high","low","close","volume",
        "close_time","quote_vol","trades","taker_base","taker_quote","ignore"
    ])
    df["open_time"] = pd.to_datetime(df["open_time"], unit="ms")
    for col in ["open","high","low","close","volume"]:
        df[col] = df[col].astype(float)

    df = df[["open_time","open","high","low","close","volume"]].set_index("open_time")

    # Drop candle terakhir (belum close)
    return df.iloc[:-1]


@_retry_dec()
async def get_ticker_24h(symbols: list[str]) -> list[dict]:
    """24h statistik harga."""
    async with httpx.AsyncClient(timeout=15) as c:
        r = await c.get(f"{BASE}/fapi/v1/ticker/24hr")
        r.raise_for_status()

    sym_set = set(symbols)
    return [
        {
            "symbol":      d["symbol"],
            "price":       float(d["lastPrice"]),
            "change_pct":  float(d["priceChangePercent"]),
            "volume_usdt": float(d["quoteVolume"]),
            "high_24h":    float(d["highPrice"]),
            "low_24h":     float(d["lowPrice"]),
        }
        for d in r.json() if d["symbol"] in sym_set
    ]


@_retry_dec()
async def get_open_interest_hist(symbol: str, period: str = "4h", limit: int = 10) -> dict:
    """Open Interest trend."""
    url = f"{BASE}/futures/data/openInterestHist"
    async with httpx.AsyncClient(timeout=15) as c:
        r = await c.get(url, params={"symbol": symbol, "period": period, "limit": limit})
        r.raise_for_status()
    data = r.json()
    if not data:
        return {"trend": "UNKNOWN", "latest": 0, "change_pct": 0}

    values = [float(d["sumOpenInterestValue"]) for d in data]
    trend  = "INCREASING" if values[-1] > values[0] else "DECREASING"
    return {
        "trend":      trend,
        "latest":     values[-1],
        "change_pct": round((values[-1] - values[0]) / values[0] * 100, 2) if values[0] else 0,
    }


@_retry_dec()
async def get_funding_rate(symbol: str) -> dict:
    """Funding rate saat ini."""
    url = f"{BASE}/fapi/v1/premiumIndex"
    async with httpx.AsyncClient(timeout=15) as c:
        r = await c.get(url, params={"symbol": symbol})
        r.raise_for_status()
    d    = r.json()
    rate = float(d.get("lastFundingRate", 0)) * 100
    return {
        "rate":   round(rate, 4),
        "signal": "HIGH_LONG" if rate > 0.05 else ("HIGH_SHORT" if rate < -0.05 else "NEUTRAL"),
    }


@_retry_dec()
async def get_long_short_ratio(symbol: str, period: str = "1h") -> dict:
    """Global Long/Short ratio."""
    url = f"{BASE}/futures/data/globalLongShortAccountRatio"
    async with httpx.AsyncClient(timeout=15) as c:
        r = await c.get(url, params={"symbol": symbol, "period": period, "limit": 2})
        r.raise_for_status()
    data = r.json()
    if not data:
        return {"long_pct": 50, "short_pct": 50, "bias": "NEUTRAL"}

    latest   = data[-1]
    long_pct = float(latest["longAccount"]) * 100
    return {
        "long_pct":  round(long_pct, 1),
        "short_pct": round(100 - long_pct, 1),
        "bias": "LONG_HEAVY" if long_pct > 60 else ("SHORT_HEAVY" if long_pct < 40 else "NEUTRAL"),
    }


@_retry_dec()
async def get_fear_greed() -> dict:
    """Fear & Greed Index dari alternative.me."""
    async with httpx.AsyncClient(timeout=15) as c:
        r = await c.get(f"{ALTME}/fng/?limit=2")
        r.raise_for_status()
    data = r.json()["data"]
    cur  = data[0]
    prev = data[1] if len(data) > 1 else cur
    val  = int(cur["value"])
    return {
        "value":     val,
        "label":     cur["value_classification"],
        "yesterday": int(prev["value"]),
        "trend":     "IMPROVING" if val > int(prev["value"]) else "DECLINING",
    }


async def get_top_movers(symbols: list[str]) -> dict:
    """Top gainers & losers."""
    tickers = await get_ticker_24h(symbols)
    sorted_t = sorted(tickers, key=lambda x: x["change_pct"], reverse=True)
    return {
        "gainers": sorted_t[:3],
        "losers":  sorted_t[-3:],
        "tickers": tickers,
    }


async def health_check() -> dict:
    """
    Startup health check — verifikasi Binance API accessible.
    Return {'ok': True} atau {'ok': False, 'error': str}
    """
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.get(f"{BASE}/fapi/v1/ping")
        if r.status_code == 200:
            return {"ok": True}
        return {"ok": False, "error": f"HTTP {r.status_code} — kemungkinan geo-block (451=blocked, 403=forbidden)"}
    except Exception as e:
        return {"ok": False, "error": str(e)}
