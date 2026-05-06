"""
agents/market_agent.py
Market recap: harga, top movers, Fear & Greed, OI, Funding Rate
"""

import asyncio
from datetime import datetime
from config.settings import settings
from data.binance_fetcher import get_top_movers, get_fear_greed, get_open_interest_hist, get_funding_rate
from utils.llm_client import ask_llm
from utils.logger import log

SYSTEM_PROMPT = """Kamu adalah analis market crypto profesional.
Buat ringkasan market harian dalam Bahasa Indonesia yang informatif dan actionable.
Gunakan data yang diberikan. Format output dengan Markdown untuk Telegram.
Jangan tambahkan disclaimer panjang — cukup 1 baris di akhir."""


def _fmt_pct(val: float) -> str:
    sign = "🟢 +" if val >= 0 else "🔴 "
    return f"{sign}{val:.2f}%"


def _fmt_price(val: float) -> str:
    if val >= 1000:   return f"${val:,.0f}"
    if val >= 1:      return f"${val:.3f}"
    return f"${val:.6f}"


async def get_market_recap() -> str:
    """Buat market recap lengkap. Return formatted Telegram message."""
    log.info("Building market recap...")

    # Fetch semua data paralel
    movers, fg = await asyncio.gather(
        get_top_movers(settings.watchlist),
        get_fear_greed(),
    )

    # Fetch OI & Funding Rate untuk BTC dan ETH
    btc_oi, eth_oi, btc_fr, eth_fr = await asyncio.gather(
        get_open_interest_hist("BTCUSDT"),
        get_open_interest_hist("ETHUSDT"),
        get_funding_rate("BTCUSDT"),
        get_funding_rate("ETHUSDT"),
    )

    # Format data untuk AI
    tickers = movers["tickers"]
    btc = next((t for t in tickers if t["symbol"] == "BTCUSDT"), None)
    eth = next((t for t in tickers if t["symbol"] == "ETHUSDT"), None)

    gainers_text = "\n".join([
        f"  {t['symbol']}: {_fmt_price(t['price'])} ({_fmt_pct(t['change_pct'])})"
        for t in movers["gainers"]
    ])
    losers_text = "\n".join([
        f"  {t['symbol']}: {_fmt_price(t['price'])} ({_fmt_pct(t['change_pct'])})"
        for t in movers["losers"]
    ])

    data_summary = f"""
DATA MARKET — {datetime.now().strftime('%d %b %Y %H:%M')} WIB

BTC: {_fmt_price(btc['price']) if btc else 'N/A'} ({_fmt_pct(btc['change_pct']) if btc else 'N/A'})
ETH: {_fmt_price(eth['price']) if eth else 'N/A'} ({_fmt_pct(eth['change_pct']) if eth else 'N/A'})

TOP GAINERS:
{gainers_text}

TOP LOSERS:
{losers_text}

FEAR & GREED INDEX: {fg['value']}/100 ({fg['label']}) — kemarin: {fg['yesterday']} ({fg['trend']})

OPEN INTEREST:
- BTC OI: {btc_oi['trend']} ({btc_oi['change_pct']:+.1f}%)
- ETH OI: {eth_oi['trend']} ({eth_oi['change_pct']:+.1f}%)

FUNDING RATE:
- BTC: {btc_fr['rate']:+.4f}% ({btc_fr['signal']})
- ETH: {eth_fr['rate']:+.4f}% ({eth_fr['signal']})
"""

    prompt = f"{data_summary}\n\nBuat market recap harian yang informatif berdasarkan data di atas. Sertakan interpretasi Fear & Greed, OI trend, dan outlook jangka pendek."

    ai_recap = await ask_llm(SYSTEM_PROMPT, prompt, max_tokens=900)

    if not ai_recap:
        # Fallback manual tanpa AI
        fg_emoji = "😱" if fg['value'] < 25 else "😰" if fg['value'] < 45 else "😐" if fg['value'] < 55 else "😊" if fg['value'] < 75 else "🤩"
        return (
            f"📊 *MARKET RECAP — {datetime.now().strftime('%d %b %Y')}*\n\n"
            f"*Major Coins:*\n"
            f"• BTC: {_fmt_price(btc['price']) if btc else 'N/A'} {_fmt_pct(btc['change_pct']) if btc else ''}\n"
            f"• ETH: {_fmt_price(eth['price']) if eth else 'N/A'} {_fmt_pct(eth['change_pct']) if eth else ''}\n\n"
            f"*Fear & Greed:* {fg_emoji} {fg['value']}/100 — {fg['label']}\n\n"
            f"*Top Gainer:* {movers['gainers'][0]['symbol'] if movers['gainers'] else 'N/A'}\n"
            f"*Top Loser:* {movers['losers'][0]['symbol'] if movers['losers'] else 'N/A'}\n\n"
            f"_⚠️ AI summary tidak tersedia_"
        )

    return ai_recap
