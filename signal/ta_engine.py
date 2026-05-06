"""
data/ta_engine.py — v5 FINAL
Perubahan major dari v4:
  - Drop incomplete candle sebelum semua kalkulasi (FIX #1)
  - ADX indicator untuk deteksi market condition (FIX #2)
  - StochRSI untuk entry timing yang lebih presisi
  - Confidence scoring lebih granular dan bermakna (0-100)
  - Market condition classification: TRENDING / RANGING / VOLATILE
  - Timeframe default: 1H entry + 4H trend + 1D macro
"""

import math
import pandas as pd
import ta as ta_lib
from dataclasses import dataclass


# ─────────────────────────────────────────────────────
#  SAFE HELPERS
# ─────────────────────────────────────────────────────

def _s(series, default=float('nan')):
    """Ambil nilai terakhir series dengan NaN guard."""
    try:
        v = float(series.iloc[-1])
        return default if (math.isnan(v) or math.isinf(v)) else v
    except Exception:
        return default

def _s2(series, default=float('nan')):
    """Ambil nilai kedua dari belakang dengan NaN guard."""
    try:
        v = float(series.iloc[-2])
        return default if (math.isnan(v) or math.isinf(v)) else v
    except Exception:
        return default


# ─────────────────────────────────────────────────────
#  DATA CLASSES
# ─────────────────────────────────────────────────────

@dataclass
class TAResult:
    symbol:    str
    interval:  str
    price:     float

    # Trend
    ema20:     float
    ema50:     float
    ema200:    float
    trend:     str       # BULLISH | BEARISH | NEUTRAL

    # Momentum
    rsi:          float
    rsi_zone:     str    # OVERBOUGHT | OVERSOLD | NEUTRAL
    macd_val:     float
    macd_signal:  float
    macd_hist:    float
    macd_cross:   str    # BULLISH | BEARISH | NONE

    # Stochastic RSI — entry precision
    stoch_k:      float
    stoch_d:      float
    stoch_cross:  str    # BULLISH | BEARISH | NONE
    stoch_zone:   str    # OVERBOUGHT | OVERSOLD | NEUTRAL

    # Market condition (ADX)
    adx:          float
    adx_condition: str   # RANGING | WEAK_TREND | TRENDING | STRONG_TREND

    # Volatility
    bb_upper:     float
    bb_mid:       float
    bb_lower:     float
    bb_pct:       float  # 0=lower band, 1=upper band
    bb_squeeze:   bool

    # Volume
    vol_ratio:    float  # current / avg20
    vol_signal:   str    # HIGH | NORMAL | LOW

    # Key levels
    support:      float
    resistance:   float
    atr:          float
    atr_pct:      float  # ATR sebagai % dari harga → ukuran volatility

    # Scoring
    bull_score:   int
    bear_score:   int
    confidence:   float  # 0–100
    valid:        bool   # data cukup untuk analisis penuh


@dataclass
class SignalLevels:
    direction:  str
    entry_lo:   float
    entry_hi:   float
    tp1:        float
    tp1_pct:    float
    tp2:        float
    tp2_pct:    float
    tp3:        float    # bonus TP3 untuk swing target
    tp3_pct:    float
    sl:         float
    sl_pct:     float
    rr_ratio:   float


# ─────────────────────────────────────────────────────
#  MAIN ANALYSIS FUNCTION
# ─────────────────────────────────────────────────────

def analyze(df: pd.DataFrame, symbol: str, interval: str) -> TAResult:
    """
    Kalkulasi semua indikator TA.
    FIX #1: Candle terakhir SELALU di-drop sebelum kalkulasi
            karena candle yang belum close menghasilkan indikator palsu.
    """
    # ══ FIX #1: DROP INCOMPLETE CANDLE ══════════════════
    # Candle terakhir dari Binance API adalah candle yang SEDANG BERJALAN
    # (belum close) — OHLC masih berubah setiap detik.
    # Kalkulasi TA harus selalu dari candle yang SUDAH CLOSE.
    if len(df) > 1:
        df = df.iloc[:-1].copy()

    if len(df) < 20:
        return _empty_result(symbol, interval)

    close = df["close"]
    high  = df["high"]
    low   = df["low"]
    vol   = df["volume"]
    price = _s(close, 0.0)

    # ── EMA ─────────────────────────────────────────────
    ema20  = _s(ta_lib.trend.EMAIndicator(close, min(20,  len(df)-1)).ema_indicator())
    ema50  = _s(ta_lib.trend.EMAIndicator(close, min(50,  len(df)-1)).ema_indicator())
    ema200 = _s(ta_lib.trend.EMAIndicator(close, min(200, len(df)-1)).ema_indicator())

    if not (math.isnan(ema20) or math.isnan(ema50)):
        if price > ema20 > ema50:   trend = "BULLISH"
        elif price < ema20 < ema50: trend = "BEARISH"
        else:                        trend = "NEUTRAL"
    else:
        trend = "NEUTRAL"

    # ── RSI ─────────────────────────────────────────────
    rsi = _s(ta_lib.momentum.RSIIndicator(close, min(14, len(df)-1)).rsi(), 50.0)
    if rsi >= 70:   rsi_zone = "OVERBOUGHT"
    elif rsi <= 30: rsi_zone = "OVERSOLD"
    else:           rsi_zone = "NEUTRAL"

    # ── MACD ────────────────────────────────────────────
    fast  = min(12, len(df)-2)
    slow  = min(26, len(df)-1)
    sig_p = min(9,  len(df)-3)
    macd_obj  = ta_lib.trend.MACD(close, slow, fast, sig_p)
    macd_val  = _s(macd_obj.macd(), 0.0)
    macd_sig  = _s(macd_obj.macd_signal(), 0.0)
    macd_hist = _s(macd_obj.macd_diff(), 0.0)
    prev_hist = _s2(macd_obj.macd_diff(), 0.0)

    if macd_hist > 0 and prev_hist <= 0:    macd_cross = "BULLISH"
    elif macd_hist < 0 and prev_hist >= 0:  macd_cross = "BEARISH"
    else:                                    macd_cross = "NONE"

    # ── STOCHASTIC RSI (entry precision) ────────────────
    stoch_len = min(14, len(df)-1)
    try:
        srsi = ta_lib.momentum.StochRSIIndicator(close, stoch_len, 3, 3)
        sk  = _s(srsi.stochrsi_k(), 0.5) * 100   # konversi ke 0-100
        sd  = _s(srsi.stochrsi_d(), 0.5) * 100
        sk2 = _s2(srsi.stochrsi_k(), 0.5) * 100
        sd2 = _s2(srsi.stochrsi_d(), 0.5) * 100
    except Exception:
        sk = sd = sk2 = sd2 = 50.0

    # Stoch cross: K crossing above D = bullish, below = bearish
    if sk > sd and sk2 <= sd2:    stoch_cross = "BULLISH"
    elif sk < sd and sk2 >= sd2:  stoch_cross = "BEARISH"
    else:                          stoch_cross = "NONE"

    if sk >= 80:    stoch_zone = "OVERBOUGHT"
    elif sk <= 20:  stoch_zone = "OVERSOLD"
    else:           stoch_zone = "NEUTRAL"

    # ── ADX — Market Condition (FIX #2) ─────────────────
    adx_len = min(14, len(df)-1)
    adx_val = _s(ta_lib.trend.ADXIndicator(high, low, close, adx_len).adx(), 0.0)

    if adx_val < 20:        adx_condition = "RANGING"
    elif adx_val < 25:      adx_condition = "WEAK_TREND"
    elif adx_val < 40:      adx_condition = "TRENDING"
    else:                   adx_condition = "STRONG_TREND"

    # ── Bollinger Bands ──────────────────────────────────
    bb_len   = min(20, len(df)-1)
    bb       = ta_lib.volatility.BollingerBands(close, bb_len, 2)
    bb_upper = _s(bb.bollinger_hband(), price * 1.02)
    bb_mid   = _s(bb.bollinger_mavg(), price)
    bb_lower = _s(bb.bollinger_lband(), price * 0.98)
    bb_pct   = max(0.0, min(1.0, _s(bb.bollinger_pband(), 0.5)))
    bw_now   = _s(bb.bollinger_wband(), 0.0)
    bw_avg   = float(bb.bollinger_wband().tail(20).mean()) if len(df) >= 20 else bw_now
    bb_squeeze = bw_now < bw_avg * 0.8 if (bw_now > 0 and bw_avg > 0) else False

    # ── Volume ───────────────────────────────────────────
    vol_avg20  = float(vol.tail(20).mean()) if len(vol) >= 5 else 1.0
    vol_ratio  = float(vol.iloc[-1]) / vol_avg20 if vol_avg20 > 0 else 1.0
    vol_signal = "HIGH" if vol_ratio >= 1.5 else ("LOW" if vol_ratio <= 0.7 else "NORMAL")

    # ── ATR ──────────────────────────────────────────────
    atr_len = min(14, len(df)-1)
    atr     = _s(ta_lib.volatility.AverageTrueRange(high, low, close, atr_len).average_true_range())
    if math.isnan(atr) or atr <= 0:
        atr = price * 0.015
    atr_pct = round(atr / price * 100, 3)

    # ── Support & Resistance ─────────────────────────────
    lb         = min(20, len(df))
    support    = float(low.tail(lb).min())
    resistance = float(high.tail(lb).max())

    # ── Confidence Scoring ───────────────────────────────
    # Setiap indikator diberi bobot berbeda berdasarkan reliabilitasnya
    bull = bear = 0

    # EMA trend (bobot 3) — konfirmasi trend utama
    if trend == "BULLISH":       bull += 3
    elif trend == "BEARISH":     bear += 3

    # RSI (bobot 2)
    if rsi_zone == "OVERSOLD":       bull += 2
    elif rsi_zone == "OVERBOUGHT":   bear += 2
    elif 45 <= rsi <= 60:            bull += 1

    # MACD (bobot 3 jika cross, 1 jika align)
    if macd_cross == "BULLISH":      bull += 3
    elif macd_cross == "BEARISH":    bear += 3
    elif macd_hist > 0:              bull += 1
    elif macd_hist < 0:              bear += 1

    # StochRSI (bobot 2 jika cross di zona ekstrim)
    if stoch_cross == "BULLISH" and sk < 50:  bull += 2
    elif stoch_cross == "BEARISH" and sk > 50: bear += 2
    elif stoch_zone == "OVERSOLD":             bull += 1
    elif stoch_zone == "OVERBOUGHT":           bear += 1

    # Bollinger Bands position (bobot 2)
    if bb_pct < 0.2:    bull += 2
    elif bb_pct > 0.8:  bear += 2

    # Volume confirmation (bobot 2 hanya jika konfirmasi trend)
    if vol_signal == "HIGH":
        if trend == "BULLISH":   bull += 2
        elif trend == "BEARISH": bear += 2

    # ADX modifier — ADX rendah = semua signal dikurangi kualitasnya
    total = bull + bear
    if total == 0:
        confidence = 50.0
    else:
        raw_conf = max(bull, bear) / total * 100

        # FIX #2: ADX modifier
        if adx_condition == "RANGING":
            raw_conf *= 0.5      # potong 50% jika ranging
        elif adx_condition == "WEAK_TREND":
            raw_conf *= 0.75     # potong 25% jika trend lemah
        elif adx_condition == "STRONG_TREND":
            raw_conf = min(100.0, raw_conf * 1.1)  # bonus 10% jika trend kuat

        confidence = round(raw_conf, 1)

    valid = len(df) >= 50 and not math.isnan(ema50)

    return TAResult(
        symbol=symbol, interval=interval, price=price,
        ema20=ema20, ema50=ema50, ema200=ema200, trend=trend,
        rsi=round(rsi, 1), rsi_zone=rsi_zone,
        macd_val=macd_val, macd_signal=macd_sig,
        macd_hist=macd_hist, macd_cross=macd_cross,
        stoch_k=round(sk, 1), stoch_d=round(sd, 1),
        stoch_cross=stoch_cross, stoch_zone=stoch_zone,
        adx=round(adx_val, 1), adx_condition=adx_condition,
        bb_upper=bb_upper, bb_mid=bb_mid, bb_lower=bb_lower,
        bb_pct=round(bb_pct, 3), bb_squeeze=bb_squeeze,
        vol_ratio=round(vol_ratio, 2), vol_signal=vol_signal,
        support=support, resistance=resistance,
        atr=round(atr, 6), atr_pct=atr_pct,
        bull_score=bull, bear_score=bear, confidence=confidence,
        valid=valid,
    )


def _empty_result(symbol: str, interval: str) -> TAResult:
    """Return result kosong (data tidak cukup)."""
    nan = float('nan')
    return TAResult(
        symbol=symbol, interval=interval, price=nan,
        ema20=nan, ema50=nan, ema200=nan, trend="NEUTRAL",
        rsi=50.0, rsi_zone="NEUTRAL",
        macd_val=0.0, macd_signal=0.0, macd_hist=0.0, macd_cross="NONE",
        stoch_k=50.0, stoch_d=50.0, stoch_cross="NONE", stoch_zone="NEUTRAL",
        adx=0.0, adx_condition="RANGING",
        bb_upper=nan, bb_mid=nan, bb_lower=nan, bb_pct=0.5, bb_squeeze=False,
        vol_ratio=1.0, vol_signal="NORMAL",
        support=nan, resistance=nan, atr=nan, atr_pct=1.5,
        bull_score=0, bear_score=0, confidence=0.0, valid=False,
    )


# ─────────────────────────────────────────────────────
#  TP/SL CALCULATOR
# ─────────────────────────────────────────────────────

def calc_levels(result: TAResult, direction: str, rr_min: float = 2.0) -> SignalLevels:
    """
    Hitung entry zone, TP1, TP2, TP3, SL.

    Logika SL:
    - LONG: SL = max(ATR-based, tepat di bawah swing low)
    - SHORT: SL = min(ATR-based, tepat di atas swing high)
    
    Logika TP:
    - TP dihitung dari SL final untuk menjamin R:R
    - TP1 = 1× R:R (target konservatif, ambil profit di sini)
    - TP2 = 1.8× R:R (target moderat)
    - TP3 = 3× R:R (swing target, boleh biarkan trailing)
    """
    price = result.price
    atr   = result.atr if (result.atr > 0 and not math.isnan(result.atr)) else price * 0.015

    if direction == "LONG":
        sl_atr  = price - atr * 1.5
        sl_swing = result.support * 0.997 if (result.support > 0 and not math.isnan(result.support)) else sl_atr
        # Pilih SL yang LEBIH RENDAH (lebih banyak ruang) untuk menghindari stop hunt
        # Tapi batasi agar tidak terlalu jauh (max 3×ATR)
        sl = max(sl_atr, sl_swing)  # gunakan yang lebih tinggi (lebih dekat ke harga)
        # Pastikan SL tidak terlalu jauh
        if (price - sl) > atr * 3:
            sl = price - atr * 2
        sl = round(sl, 4)
        entry_lo = round(price * 0.9990, 4)
        entry_hi = round(price * 1.0010, 4)

    else:  # SHORT
        sl_atr   = price + atr * 1.5
        sl_swing = result.resistance * 1.003 if (result.resistance > 0 and not math.isnan(result.resistance)) else sl_atr
        sl = min(sl_atr, sl_swing)
        if (sl - price) > atr * 3:
            sl = price + atr * 2
        sl = round(sl, 4)
        entry_lo = round(price * 0.9990, 4)
        entry_hi = round(price * 1.0010, 4)

    # TP dihitung dari SL final — menjamin R:R akurat
    sl_dist = abs(price - sl)
    if sl_dist == 0:
        sl_dist = atr * 1.5

    tp1_d = sl_dist * rr_min
    tp2_d = sl_dist * rr_min * 1.8
    tp3_d = sl_dist * rr_min * 3.0  # swing target

    if direction == "LONG":
        tp1 = round(price + tp1_d, 4)
        tp2 = round(price + tp2_d, 4)
        tp3 = round(price + tp3_d, 4)
    else:
        tp1 = round(price - tp1_d, 4)
        tp2 = round(price - tp2_d, 4)
        tp3 = round(price - tp3_d, 4)

    rr_actual = round(abs(price - tp1) / sl_dist, 2) if sl_dist > 0 else 0

    def _pct(target):
        return round(abs(price - target) / price * 100, 2)

    return SignalLevels(
        direction=direction,
        entry_lo=entry_lo, entry_hi=entry_hi,
        tp1=tp1, tp1_pct=_pct(tp1),
        tp2=tp2, tp2_pct=_pct(tp2),
        tp3=tp3, tp3_pct=_pct(tp3),
        sl=sl, sl_pct=_pct(sl),
        rr_ratio=rr_actual,
    )
