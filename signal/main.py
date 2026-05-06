"""
main.py — Crypto AI Agent FINAL
Jadwal:
  07:00 WIB → Morning briefing (news + market recap)
  :05 tiap jam → Signal scan (setelah candle 1H close)
  21:00 WIB → Evening recap + rekap signal

Startup health check: verifikasi Binance + Telegram sebelum mulai.
"""

import asyncio
import os
from datetime import time as dtime

import pytz
from telegram import Update
from telegram.error import TelegramError
from telegram.ext import Application, CommandHandler, ContextTypes
from telegram.constants import ParseMode

from config.settings import settings
from agents.news_agent import get_news_summary
from agents.market_agent import get_market_recap
from agents.signal_agent import run_signal_scan, build_signal_recap
from data.binance_fetcher import health_check
from utils.database import init_db, count_today
from utils.logger import log

WIB = pytz.timezone("Asia/Jakarta")


# ═══════════════════════════════════════════════════════
#  HELPER
# ═══════════════════════════════════════════════════════

async def _send(bot, chat_id, text: str):
    """Kirim pesan — auto-split + fallback plain text jika Markdown gagal."""
    limit  = 4000
    chunks = [text[i:i+limit] for i in range(0, len(text), limit)]
    for chunk in chunks:
        try:
            await bot.send_message(chat_id=chat_id, text=chunk,
                                   parse_mode=ParseMode.MARKDOWN)
        except TelegramError:
            try:
                await bot.send_message(chat_id=chat_id, text=chunk)
            except TelegramError as e:
                log.error(f"_send failed: {e}")
        if len(chunks) > 1:
            await asyncio.sleep(0.5)


# ═══════════════════════════════════════════════════════
#  STARTUP HEALTH CHECK
# ═══════════════════════════════════════════════════════

async def run_health_check(bot, chat_id: str) -> bool:
    """
    Cek Binance API accessibility saat startup.
    Kirim laporan ke Telegram agar user tahu kondisi bot.
    """
    log.info("Running startup health check...")
    result = await health_check()

    if result["ok"]:
        log.info("Health check passed: Binance API accessible ✅")
        return True
    else:
        err = result.get("error", "unknown")
        log.error(f"Health check FAILED: {err}")
        try:
            await bot.send_message(
                chat_id=chat_id,
                text=(
                    "⚠️ *STARTUP WARNING*\n\n"
                    f"Binance API tidak dapat diakses:\n`{err}`\n\n"
                    "Kemungkinan penyebab:\n"
                    "• VPS di-geo-block oleh Binance (coba VPS di Singapore/Asia)\n"
                    "• Koneksi VPS bermasalah\n\n"
                    "_Signal scan tidak akan berjalan sampai ini diselesaikan._"
                ),
                parse_mode=ParseMode.MARKDOWN,
            )
        except Exception:
            pass
        return False


# ═══════════════════════════════════════════════════════
#  SCHEDULED JOBS
# ═══════════════════════════════════════════════════════

async def job_morning_briefing(context: ContextTypes.DEFAULT_TYPE):
    """07:00 WIB — News + Market Recap"""
    log.info("Running morning briefing...")
    chat_id = settings.telegram_chat_id

    await _send(context.bot, chat_id,
        "☀️ *SELAMAT PAGI!*\nMenyiapkan briefing harian crypto...")

    results = await asyncio.gather(
        get_news_summary(),
        get_market_recap(),
        return_exceptions=True,
    )
    for r in results:
        if isinstance(r, Exception):
            log.error(f"Morning briefing partial error: {r}")
        elif r:
            await _send(context.bot, chat_id, r)


async def job_signal_scan(context: ContextTypes.DEFAULT_TYPE):
    """
    Dijalankan setiap jam di menit :05 (setelah candle 1H close di :00).
    Jika tidak ada signal valid, diam saja — tidak kirim pesan kosong.
    """
    log.info("Running hourly signal scan...")
    chat_id = settings.telegram_chat_id
    try:
        signals = await run_signal_scan()
        for sig in signals:
            await _send(context.bot, chat_id, sig)
            await asyncio.sleep(1.5)
    except Exception as e:
        log.error(f"job_signal_scan error: {e}")


async def job_evening_recap(context: ContextTypes.DEFAULT_TYPE):
    """21:00 WIB — Market Recap Malam + Rekap Signal"""
    log.info("Running evening recap...")
    chat_id = settings.telegram_chat_id

    results = await asyncio.gather(
        get_market_recap(),
        build_signal_recap(),
        return_exceptions=True,
    )

    market_msg = results[0] if not isinstance(results[0], Exception) else None
    recap_msg  = results[1] if not isinstance(results[1], Exception) else None

    if isinstance(results[0], Exception): log.error(f"Evening market: {results[0]}")
    if isinstance(results[1], Exception): log.error(f"Evening recap: {results[1]}")

    if market_msg: await _send(context.bot, chat_id, f"🌆 *RECAP MALAM*\n\n{market_msg}")
    if recap_msg:  await _send(context.bot, chat_id, recap_msg)


# ═══════════════════════════════════════════════════════
#  COMMAND HANDLERS
# ═══════════════════════════════════════════════════════

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tf = settings.entry_timeframe.upper()
    await update.message.reply_text(
        "🤖 *Crypto AI Agent — Aktif!*\n\n"
        "*Jadwal Otomatis (WIB):*\n"
        "• ☀️ 07:00 — News + Market Recap\n"
        f"• 📈 :05 tiap jam — Signal Scan ({tf} timeframe)\n"
        "• 🌆 21:00 — Evening Recap + Rekap Signal\n\n"
        "*Perintah Manual:*\n"
        "/news — Berita terbaru\n"
        "/recap — Market recap\n"
        "/signal — Scan signal sekarang\n"
        "/signal\\_recap — Rekap signal hari ini\n"
        "/status — Status bot\n"
        "/help — Bantuan",
        parse_mode=ParseMode.MARKDOWN,
    )


async def cmd_news(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("⏳ Mengambil berita...")
    try:
        msg = await get_news_summary()
        await _send(context.bot, update.effective_chat.id, msg)
    except Exception as e:
        log.error(f"cmd_news: {e}")
        await update.message.reply_text("⚠️ Gagal mengambil berita. Coba lagi nanti.")


async def cmd_recap(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("⏳ Menyiapkan market recap...")
    try:
        msg = await get_market_recap()
        await _send(context.bot, update.effective_chat.id, msg)
    except Exception as e:
        log.error(f"cmd_recap: {e}")
        await update.message.reply_text("⚠️ Gagal mengambil recap. Coba lagi nanti.")


async def cmd_signal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("🔍 Scanning signal...")
    try:
        signals = await run_signal_scan()
        if not signals:
            await update.message.reply_text(
                "Tidak ada setup valid saat ini.\n"
                "_Pasar mungkin sideways atau belum ada konfluens._",
                parse_mode=ParseMode.MARKDOWN,
            )
        else:
            for sig in signals:
                await _send(context.bot, update.effective_chat.id, sig)
                await asyncio.sleep(1)
    except Exception as e:
        log.error(f"cmd_signal: {e}")
        await update.message.reply_text("⚠️ Signal scan error. Coba lagi nanti.")


async def cmd_signal_recap(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("⏳ Menyiapkan rekap signal...")
    try:
        msg = await build_signal_recap()
        await _send(context.bot, update.effective_chat.id, msg)
    except Exception as e:
        log.error(f"cmd_signal_recap: {e}")
        await update.message.reply_text("⚠️ Rekap signal error.")


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    today_cnt = await count_today()
    tf        = settings.entry_timeframe.upper()
    msg = (
        "✅ *Bot Status: AKTIF*\n\n"
        "🗓️ *Jadwal (WIB):*\n"
        f"• 07:00 — News + Market Recap\n"
        f"• :05 tiap jam — Signal Scan\n"
        f"• 21:00 — Evening Recap\n\n"
        f"📊 *Watchlist:* `{', '.join(settings.watchlist)}`\n"
        f"⏱ *Entry TF:* `{tf}` + `4H` + `1D`\n"
        f"🤖 *Model AI:* `{settings.openrouter_model}`\n"
        f"📈 *Signal hari ini:* {today_cnt}/{settings.max_signals_per_day}\n"
        f"⚖️ *Min R:R:* 1:{settings.min_rr_ratio}  |  *Min Conf:* {settings.min_confidence}%"
    )
    await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN)


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📖 *BANTUAN*\n\n"
        "Bot ini mengirim:\n"
        "1️⃣ Berita crypto + market recap pagi hari\n"
        "2️⃣ Signal trading futures tiap jam (jika ada setup)\n"
        "3️⃣ Rekap performa signal malam hari\n\n"
        "*Tips management signal:*\n"
        "• Tunggu harga masuk entry zone sebelum open posisi\n"
        "• Ambil profit di TP1, pindah SL ke entry (risk-free)\n"
        "• Biarkan sisa posisi berjalan ke TP2/TP3\n"
        "• Max 1-2% modal per trade\n\n"
        "⚠️ _Signal adalah analisis teknikal — bukan jaminan profit._",
        parse_mode=ParseMode.MARKDOWN,
    )


# ═══════════════════════════════════════════════════════
#  INIT & MAIN
# ═══════════════════════════════════════════════════════

async def post_init(app: Application):
    """Dijalankan setelah bot connect — setup DB, health check, notif startup."""
    await init_db()

    # Health check: cek Binance API
    binance_ok = await run_health_check(app.bot, settings.telegram_chat_id)

    tf = settings.entry_timeframe.upper()
    status_icon = "✅" if binance_ok else "⚠️"

    try:
        await app.bot.send_message(
            chat_id=settings.telegram_chat_id,
            text=(
                f"{status_icon} *Crypto AI Agent Started*\n\n"
                f"Model: `{settings.openrouter_model}`\n"
                f"Watchlist: `{', '.join(settings.watchlist)}`\n"
                f"Entry TF: `{tf}` + `4H` + `1D`\n"
                f"Binance API: {'✅ OK' if binance_ok else '⚠️ CHECK LOG'}\n\n"
                "Jadwal:\n"
                "• 07:00 — News + Recap\n"
                f"• :05 tiap jam — Signal ({tf})\n"
                "• 21:00 — Evening + Rekap"
            ),
            parse_mode=ParseMode.MARKDOWN,
        )
    except Exception as e:
        log.warning(f"Startup notification failed: {e}")


def main():
    log.info("Starting Crypto AI Agent...")
    os.makedirs("data", exist_ok=True)
    os.makedirs("logs", exist_ok=True)

    app = (
        Application.builder()
        .token(settings.telegram_token)
        .post_init(post_init)
        .build()
    )

    for cmd, handler in [
        ("start",        cmd_start),
        ("help",         cmd_help),
        ("news",         cmd_news),
        ("recap",        cmd_recap),
        ("signal",       cmd_signal),
        ("signal_recap", cmd_signal_recap),
        ("status",       cmd_status),
    ]:
        app.add_handler(CommandHandler(cmd, handler))

    jq = app.job_queue

    # 07:00 WIB — Morning briefing
    jq.run_daily(
        job_morning_briefing,
        time=dtime(hour=7, minute=0, tzinfo=WIB),
        name="morning_briefing",
    )

    # Setiap jam di menit :05 — signal scan
    # Candle 1H close di :00, tunggu 5 menit agar data settle di Binance
    jq.run_repeating(
        job_signal_scan,
        interval=3600,       # setiap 3600 detik (1 jam)
        first=300,           # mulai 5 menit setelah bot start, lalu tiap jam
        name="signal_scan",
    )

    # 21:00 WIB — Evening recap + rekap signal
    jq.run_daily(
        job_evening_recap,
        time=dtime(hour=21, minute=0, tzinfo=WIB),
        name="evening_recap",
    )

    log.info(
        f"Scheduler: 07:00 briefing | :05 hourly signal ({settings.entry_timeframe}) "
        f"| 21:00 recap"
    )
    log.info("Bot running. Ctrl+C to stop.")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
