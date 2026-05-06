"""
agents/news_agent.py
Ambil & ringkas berita crypto harian.
re import dipindah ke top-level (fix dari sebelumnya).
"""

import re
import aiohttp
from datetime import datetime
from config.settings import settings
from utils.llm_client import ask_llm
from utils.logger import log

CRYPTOPANIC_URL = "https://cryptopanic.com/api/v1/posts/"
RSS_FEEDS = [
    "https://cointelegraph.com/rss",
    "https://feeds.feedburner.com/CoinDesk",
]

SYS_PROMPT = """Kamu adalah analis crypto profesional yang menulis briefing harian dalam Bahasa Indonesia.
Ringkas berita crypto terbaru menjadi 5 poin singkat dan informatif.
Format:
📰 *CRYPTO NEWS — {date}*

1. [emoji] **Judul singkat** — penjelasan 1 kalimat
2. [emoji] **Judul singkat** — penjelasan 1 kalimat
3. [emoji] **Judul singkat** — penjelasan 1 kalimat
4. [emoji] **Judul singkat** — penjelasan 1 kalimat
5. [emoji] **Judul singkat** — penjelasan 1 kalimat

💡 *Sentimen:* [BULLISH/BEARISH/NETRAL] — alasan 1 kalimat

Pilih emoji kontekstual: ⚠️ negatif, 🚀 positif, 📊 data, 🏛️ regulasi, 🔗 teknis."""


async def _fetch_cryptopanic() -> list[str]:
    if not settings.cryptopanic_token:
        return []
    try:
        params = {"auth_token": settings.cryptopanic_token, "public": "true",
                  "kind": "news", "filter": "hot"}
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as s:
            async with s.get(CRYPTOPANIC_URL, params=params) as r:
                if r.status != 200:
                    return []
                data = await r.json()
                return [f"- {item['title']}" for item in data.get("results", [])[:15]]
    except Exception as e:
        log.warning(f"CryptoPanic failed: {e}")
        return []


async def _fetch_rss() -> list[str]:
    """RSS fallback — re module sudah diimport di top-level"""
    headlines = []
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as s:
        for url in RSS_FEEDS:
            try:
                async with s.get(url) as r:
                    if r.status != 200:
                        continue
                    text = await r.text()
                    titles = re.findall(r'<title><!\[CDATA\[(.*?)\]\]></title>', text)
                    if not titles:
                        titles = re.findall(r'<title>(.*?)</title>', text)
                    headlines += [f"- {t.strip()}" for t in titles[1:8]]
            except Exception as e:
                log.warning(f"RSS [{url}]: {e}")
    return headlines


async def get_news_summary() -> str:
    log.info("Fetching crypto news...")

    headlines = await _fetch_cryptopanic()
    if not headlines:
        log.info("CryptoPanic unavailable, trying RSS...")
        headlines = await _fetch_rss()

    if not headlines:
        return "📰 *CRYPTO NEWS*\n\n⚠️ Gagal mengambil berita. Coba /news lagi nanti."

    today = datetime.now().strftime("%d %b %Y")
    summary = await ask_llm(
        SYS_PROMPT.replace("{date}", today),
        f"Berikut headline crypto terbaru:\n\n{chr(10).join(headlines)}\n\nRingkas menjadi 5 poin utama.",
        max_tokens=800,
    )

    if not summary:
        return f"📰 *CRYPTO NEWS — {today}*\n\n" + "\n".join(headlines[:5]) + "\n\n_⚠️ AI unavailable_"

    return summary
