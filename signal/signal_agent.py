"""
agents/signal_agent.py — v4 FINAL

Perubahan dari v3:
  - Timeframe: entry 1H (default) atau 30m (via config), trend 4H + 1D
  - ADX gate: market RANGING → skip signal (FIX #2)
  - StochRSI cross digunakan dalam confluence
  - TP3 ditambahkan (swing target)
  - Pesan signal lebih informatif + ADX condition ditampilkan
  - Scan setiap jam di :05 (setelah candle close) — bukan fixed daily
"""

import asyncio
import os
from config.settings import settings
from data.binance_fetcher import (
    get_klines, get_funding_rate, get_long_short_ratio,
    get_open_interest_hist, get_ticker_24h,
)
from data.ta_engine import analyze, calc_levels, TAResult
from utils.llm_client import ask_llm
from utils.database import (
    is_duplicate, save_signal, count_today,
    get_signals_for_recap, update_signal_status,
)
from utils.logger import log

# Timeframe setup — bisa diubah via env
# Entry TF: 1h (default) atau 30m
# Trend TF: 4h (medium) dan 1d (macro)
ENTRY_TF  = os.getenv("ENTRY_TIMEFRAME", "1h")
INTERVALS = [
    (ENTRY_TF, 200),   # entry — paling banyak candle untuk indikator akurat
    ("4h",     150),   # trend medium-term
    ("1d",     100),   # macro bias
]

SYS_NARRATION = """Kamu adalah trader crypto profesional dengan pengalaman 10 tahun di futures market.
Tulis narasi analisis teknikal dalam Bahasa Indonesia — 2-3 kalimat.
Sebutkan: (1) kondisi trend saat ini, (2) indikator utama yang mendukung, (3) area kunci yang perlu diperhatikan.
Jangan ulangi angka TP/SL. Jangan tulis disclaimer."""


def _fmt(val: float) -> str:
    """Format harga crypto dengan presisi yang tepat."""
    if val >= 10000: return f"${val:,.1f}"
    if val >= 1000:  return f"${val:,.2f}"
    if val >= 1:     return f"${val:.4f}"
    return f"${val:.6f}"


def _conf_label(score: float) -> str:
    if score >= 80: return "🔥 STRONG"
    if score >= 65: return "✅ GOOD"
    if score >= 55: return "⚡ MODERATE"
    return "⚠️ WEAK"


def _adx_label(condition: str) -> str:
    labels = {
        "RANGING":     "🔀 Sideways",
        "WEAK_TREND":  "〰️ Trend lemah",
        "TRENDING":    "📈 Trending",
        "STRONG_TREND": "🚀 Trend kuat",
    }
    return labels.get(condition, condition)


async def _analyze_multi_tf(symbol: str) -> dict | None:
    """Analisis 3 timeframe secara paralel."""
    try:
        dfs = await asyncio.gather(*[get_klines(symbol, iv, lim) for iv, lim in INTERVALS])
    except Exception as e:
        log.error(f"Kline fetch [{symbol}]: {e}")
        return None

    results = {}
    for i, (iv, _) in enumerate(INTERVALS):
        df = dfs[i]
        if len(df) < 50:
            log.warning(f"{symbol} {iv}: only {len(df)} candles after drop — skip")
            return None
        ta = analyze(df, symbol, iv)
        if not ta.valid:
            log.warning(f"{symbol} {iv}: TAResult invalid — skip")
            return None
        results[iv] = ta
    return results


def _determine_direction(ta_map: dict) -> tuple[str | None, str]:
    """
    Multi-TF confluence vote dengan ADX gate.
    Return: (direction, reason)
    
    FIX #2: Jika entry TF ADX < 20 (RANGING) → return None.
    """
    entry_ta = ta_map[ENTRY_TF]

    # ── ADX GATE (FIX #2) ────────────────────────────────
    if entry_ta.adx_condition == "RANGING":
        return None, f"ADX {entry_ta.adx:.1f} — market sideways, skip"

    # ── Confluence vote dengan weight ────────────────────
    votes   = {"BULLISH": 0, "BEARISH": 0}
    weights = {ENTRY_TF: 1, "4h": 2, "1d": 3}

    for tf, ta in ta_map.items():
        if ta.trend in votes:
            votes[ta.trend] += weights.get(tf, 1)

    # 1D hard filter: jika 1D ADX > 25 dan trend kuat → blokir berlawanan arah
    daily = ta_map.get("1d")
    if daily and daily.adx_condition in ("TRENDING", "STRONG_TREND"):
        if daily.trend == "BEARISH": votes["BULLISH"] = max(0, votes["BULLISH"] - 2)
        if daily.trend == "BULLISH": votes["BEARISH"] = max(0, votes["BEARISH"] - 2)

    # StochRSI cross di entry TF menambah bobot
    if entry_ta.stoch_cross == "BULLISH": votes["BULLISH"] += 1
    elif entry_ta.stoch_cross == "BEARISH": votes["BEARISH"] += 1

    if votes["BULLISH"] >= 3 and votes["BULLISH"] > votes["BEARISH"]:
        return "LONG", f"Confluence score: {votes['BULLISH']}"
    if votes["BEARISH"] >= 3 and votes["BEARISH"] > votes["BULLISH"]:
        return "SHORT", f"Confluence score: {votes['BEARISH']}"

    return None, f"Insufficient confluence: {votes}"


def _format_signal(symbol, levels, ta_map, funding, ls_ratio, oi, narration) -> str:
    entry_ta  = ta_map[ENTRY_TF]
    daily_ta  = ta_map.get("1d")
    tf4_ta    = ta_map.get("4h")
    direction = levels.direction

    conf_label = _conf_label(entry_ta.confidence)
    lev_sug    = "2x–3x" if entry_ta.confidence < 65 else ("5x–7x" if entry_ta.confidence >= 80 else "3x–5x")

    # Arah trend tiap TF
    def trend_icon(t):
        return "⬆️" if t == "BULLISH" else ("⬇️" if t == "BEARISH" else "➡️")

    tf_4h_trend = trend_icon(tf4_ta.trend) if tf4_ta else "❓"
    tf_1d_trend = trend_icon(daily_ta.trend) if daily_ta else "❓"

    lines = [
        f"{'📈' if direction == 'LONG' else '📉'} *{symbol} {direction}*  |  {conf_label} `{entry_ta.confidence:.0f}%`",
        f"⏱ `{ENTRY_TF.upper()}` chart  |  4H {tf_4h_trend}  1D {tf_1d_trend}",
        "",
        f"┌ *Entry:*   {_fmt(levels.entry_lo)} – {_fmt(levels.entry_hi)}",
        f"├ 🎯 *TP1*  `+{levels.tp1_pct}%`  →  {_fmt(levels.tp1)}",
        f"├ 🎯 *TP2*  `+{levels.tp2_pct}%`  →  {_fmt(levels.tp2)}",
        f"├ 🚀 *TP3*  `+{levels.tp3_pct}%`  →  {_fmt(levels.tp3)}  _(swing)_",
        f"├ 🛑 *SL*    `-{levels.sl_pct}%`   →  {_fmt(levels.sl)}",
        f"└ ⚖️ *R:R*  1:{levels.rr_ratio}  |  Leverage _{lev_sug} (saran)_",
        "",
        "📊 *Indikator*",
        f"• EMA   `{entry_ta.trend}`  |  ADX `{entry_ta.adx:.1f}` {_adx_label(entry_ta.adx_condition)}",
        f"• RSI   `{entry_ta.rsi}` ({entry_ta.rsi_zone})  |  MACD `{entry_ta.macd_cross}`",
        f"• StochRSI  K:`{entry_ta.stoch_k}` D:`{entry_ta.stoch_d}` ({entry_ta.stoch_zone})",
        f"• Vol   `{entry_ta.vol_signal}` ({entry_ta.vol_ratio}×avg)  |  BB {'🟡 Squeeze' if entry_ta.bb_squeeze else 'Normal'}",
        f"• OI    `{oi['trend']}` ({oi['change_pct']:+.1f}%)  |  FR `{funding['rate']:+.4f}%`",
        f"• L/S   {ls_ratio.get('long_pct', 50):.0f}% Long / {ls_ratio.get('short_pct', 50):.0f}% Short",
    ]

    if narration:
        lines += ["", f"💬 _{narration}_"]

    lines += [
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━━",
        "⚠️ _Bukan financial advice. Kelola risiko dengan bijak._",
        f"_Saran: ambil TP1 dulu, pindah SL ke entry setelah TP1 hit._",
    ]
    return "\n".join(lines)


async def scan_symbol(symbol: str) -> str | None:
    """
    Analisis satu symbol.
    Return formatted signal message, atau None jika tidak ada setup valid.
    """
    if await count_today() >= settings.max_signals_per_day:
        log.debug(f"Daily limit reached, skip {symbol}")
        return None

    ta_map = await _analyze_multi_tf(symbol)
    if not ta_map:
        return None

    direction, reason = _determine_direction(ta_map)
    if not direction:
        log.debug(f"{symbol}: {reason}")
        return None

    entry_ta = ta_map[ENTRY_TF]

    if entry_ta.confidence < settings.min_confidence:
        log.debug(f"{symbol}: conf {entry_ta.confidence}% < {settings.min_confidence}%")
        return None

    levels = calc_levels(entry_ta, direction, settings.min_rr_ratio)

    if levels.rr_ratio < settings.min_rr_ratio:
        log.debug(f"{symbol}: R:R {levels.rr_ratio} below {settings.min_rr_ratio}")
        return None

    if await is_duplicate(symbol, direction, entry_ta.price):
        log.debug(f"{symbol}: duplicate, skip")
        return None

    # Fetch futures data tambahan (paralel)
    funding, ls_ratio, oi = await asyncio.gather(
        get_funding_rate(symbol),
        get_long_short_ratio(symbol),
        get_open_interest_hist(symbol, "1h", 6),
    )

    # Block jika funding rate ekstrem berlawanan arah
    if direction == "LONG"  and funding["rate"] >  0.1:
        log.info(f"{symbol}: funding too high for LONG ({funding['rate']:+.4f}%)")
        return None
    if direction == "SHORT" and funding["rate"] < -0.1:
        log.info(f"{symbol}: funding too negative for SHORT")
        return None

    # OI confirmation: OI harus INCREASING untuk LONG, tidak wajib untuk SHORT
    if direction == "LONG" and oi["trend"] == "DECREASING" and oi["change_pct"] < -5:
        log.debug(f"{symbol}: OI decreasing significantly, skip LONG")
        return None

    # AI narration
    ta_text = (
        f"{symbol} {direction} | {ENTRY_TF.upper()} entry\n"
        f"Trend {ENTRY_TF}/{('4h')}/{('1d')}: {entry_ta.trend}/{ta_map.get('4h',entry_ta).trend}/{ta_map.get('1d',entry_ta).trend}\n"
        f"ADX:{entry_ta.adx:.1f}({entry_ta.adx_condition}) RSI:{entry_ta.rsi}({entry_ta.rsi_zone})\n"
        f"MACD:{entry_ta.macd_cross} StochRSI K:{entry_ta.stoch_k} D:{entry_ta.stoch_d} ({entry_ta.stoch_cross})\n"
        f"BB%:{entry_ta.bb_pct} Squeeze:{entry_ta.bb_squeeze} Vol:{entry_ta.vol_signal}\n"
        f"OI:{oi['trend']}({oi['change_pct']:+.1f}%) Funding:{funding['rate']:+.4f}%"
    )
    narration = await ask_llm(SYS_NARRATION, ta_text, max_tokens=180)

    msg = _format_signal(symbol, levels, ta_map, funding, ls_ratio, oi, narration)

    await save_signal(
        symbol, direction, entry_ta.price,
        levels.tp1, levels.tp2, levels.sl,
        levels.rr_ratio, entry_ta.confidence,
    )

    log.info(
        f"✅ Signal: {symbol} {direction} | {ENTRY_TF} | "
        f"ADX={entry_ta.adx:.1f}({entry_ta.adx_condition}) | "
        f"conf={entry_ta.confidence}% | R:R=1:{levels.rr_ratio}"
    )
    return msg


async def run_signal_scan() -> list[str]:
    """Scan semua watchlist. Dijalankan setiap jam di :05."""
    log.info(f"Signal scan [{ENTRY_TF} TF] | {len(settings.watchlist)} symbols")
    messages = []
    for symbol in settings.watchlist:
        try:
            msg = await scan_symbol(symbol)
            if msg:
                messages.append(msg)
            await asyncio.sleep(0.5)
        except Exception as e:
            log.error(f"scan_symbol [{symbol}]: {e}")
    log.info(f"Scan done: {len(messages)} signal(s)")
    return messages


async def build_signal_recap() -> str:
    """Rekap signal hari ini beserta status (TP1/TP2/SL hit)."""
    signals = await get_signals_for_recap(days_back=1)
    if not signals:
        return "📋 *REKAP SIGNAL HARI INI*\n\n_Belum ada signal yang dikirim hari ini._"

    # Update status open signals
    open_syms = [s["symbol"] for s in signals if s["status"] == "OPEN"]
    if open_syms:
        try:
            tickers   = await get_ticker_24h(list(set(open_syms)))
            price_map = {t["symbol"]: t["price"] for t in tickers}
            for s in signals:
                if s["status"] == "OPEN" and s["symbol"] in price_map:
                    await update_signal_status(s["symbol"], price_map[s["symbol"]])
        except Exception as e:
            log.warning(f"Recap status update: {e}")
        signals = await get_signals_for_recap(days_back=1)

    emoji = {"OPEN":"🔵","TP1_HIT":"🟢","TP2_HIT":"💰","SL_HIT":"🔴","EXPIRED":"⚪"}
    tp1 = tp2 = sl_c = 0

    lines = ["📋 *REKAP SIGNAL HARI INI*", ""]
    for s in signals:
        st    = s["status"]
        arrow = "⬆️" if s["direction"] == "LONG" else "⬇️"
        t     = s["sent_at"][11:16] if len(s["sent_at"]) > 16 else ""
        if st == "TP1_HIT":  tp1  += 1
        elif st == "TP2_HIT": tp2  += 1
        elif st == "SL_HIT":  sl_c += 1
        lines.append(
            f"{emoji.get(st,'⚪')} {arrow} *{s['symbol']}* {s['direction']}  "
            f"R:R 1:{s['rr_ratio']}  `{st}`  _{t}_"
        )

    total    = len(signals)
    win_rate = round((tp1 + tp2) / total * 100) if total > 0 else 0
    open_cnt = total - tp1 - tp2 - sl_c

    lines += [
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━",
        f"📊 Total {total}  |  💰 TP2:{tp2}  🟢 TP1:{tp1}  🔴 SL:{sl_c}  🔵 Open:{open_cnt}",
        f"🏆 *Win Rate:* `{win_rate}%`",
        "",
        "_Status diperbarui otomatis._",
    ]
    return "\n".join(lines)
