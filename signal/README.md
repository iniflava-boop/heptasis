# 🤖 Crypto AI Agent

Bot Telegram untuk **daily news**, **market recap**, dan **signal trading futures crypto** — powered by Binance API + OpenRouter AI.

> ⚠️ **Disclaimer:** Signal yang dihasilkan adalah analisis teknikal otomatis, bukan jaminan profit. Selalu gunakan manajemen risiko yang baik. Trading futures berisiko tinggi.

---

## ✨ Fitur

| Fitur | Waktu | Keterangan |
|-------|-------|------------|
| 📰 Daily News | 07:00 WIB | 5 poin berita crypto terpenting (AI-summarized) |
| 📊 Market Recap | 07:00 & 21:00 WIB | Harga, Fear & Greed, OI, Funding Rate |
| 📈 Signal Trading | Tiap jam :05 | Entry Zone, TP1, TP2, TP3, SL, R:R ≥ 1:2 |
| 📋 Rekap Signal | 21:00 WIB | Status TP/SL hit otomatis per signal |

---

## 🏗️ Arsitektur

```
crypto_agent/
├── main.py                    # Entry point — Telegram bot + scheduler
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
├── install.sh                 # One-command VPS setup
├── Makefile                   # Shortcut commands
├── .env.example               # Template konfigurasi
│
├── agents/
│   ├── news_agent.py          # Ambil & ringkas berita crypto
│   ├── market_agent.py        # Market recap (harga, F&G, OI)
│   └── signal_agent.py        # Signal trading (multi-TF + AI narration)
│
├── config/
│   └── settings.py            # Centralized config dari .env
│
├── data/
│   ├── binance_fetcher.py     # Binance Futures API client (no key needed)
│   └── ta_engine.py           # Technical analysis engine
│
└── utils/
    ├── database.py            # SQLite async (signal history & state)
    ├── llm_client.py          # OpenRouter wrapper
    └── logger.py              # Loguru (auto-rotate logs)
```

---

## ⚙️ Tech Stack

| Komponen | Teknologi |
|----------|-----------|
| Language | Python 3.11 |
| Telegram | python-telegram-bot v21 (async + built-in scheduler) |
| AI/LLM | OpenRouter (deepseek, claude, gpt — bebas pilih) |
| Market Data | Binance Futures API (**gratis, tanpa API key**) |
| Sentiment | Alternative.me Fear & Greed Index (**gratis**) |
| TA | Library `ta` — EMA, RSI, MACD, BB, ATR, **ADX**, **StochRSI** |
| Database | SQLite async (signal history, deduplication) |
| Deploy | Docker + docker-compose |

---

## 📊 Signal Engine

### Timeframe
- **Entry:** `1H` (default) atau `30m` — bisa diubah via `.env`
- **Trend:** `4H` (medium-term direction)
- **Macro:** `1D` (overall bias filter)

### Indikator
| Indikator | Fungsi |
|-----------|--------|
| EMA 20/50/200 | Trend direction |
| RSI (14) | Momentum overbought/oversold |
| MACD (12/26/9) | Momentum cross |
| **ADX (14)** | **Market condition filter — block signal saat sideways** |
| **Stochastic RSI** | **Entry precision** |
| Bollinger Bands (20,2) | Volatility & squeeze detection |
| ATR (14) | TP/SL calculation |
| Volume | Konfirmasi breakout |

### Filter Signal
- ✅ ADX ≥ 20 (market trending, bukan sideways)
- ✅ Multi-TF confluence (min weighted score 3)
- ✅ Confidence score ≥ 60% (default)
- ✅ R:R ≥ 1:2 (default)
- ✅ Funding rate filter (tidak melawan extreme funding)
- ✅ OI confirmation untuk LONG
- ✅ Deduplication (tidak kirim signal sama dalam 6 jam)
- ✅ Max 5 signal per hari

### TP/SL
- **SL:** ATR-based + refined ke swing high/low
- **TP1:** `SL distance × R:R` (target konservatif — ambil profit di sini)
- **TP2:** `SL distance × R:R × 1.8`
- **TP3:** `SL distance × R:R × 3.0` (swing target)

---

## 🚀 Quick Start (VPS)

### Prerequisites
- VPS Ubuntu 22.04 / Debian 12 (min. 1GB RAM)
- VPS di Asia (Singapore, JP, dll) — hindari US/EU karena Binance geo-block

### Langkah 1 — Siapkan API Keys

1. **Telegram Bot Token** → Chat `@BotFather`, buat bot baru dengan `/newbot`
2. **Telegram Chat ID** → Tambahkan bot ke channel/group sebagai admin, ambil ID
3. **OpenRouter API Key** → Daftar di [openrouter.ai](https://openrouter.ai) (ada free tier)

> 💡 Tidak perlu Binance API key — semua market data diambil dari endpoint publik.

### Langkah 2 — Deploy

```bash
# Clone repository
git clone https://github.com/YOUR_USERNAME/crypto-agent.git
cd crypto-agent

# Jalankan installer (install Docker otomatis jika belum ada)
bash install.sh
```

Installer akan:
- ✅ Install Docker + Docker Compose otomatis
- ✅ Buat file `.env` dari template
- ✅ Validasi semua env vars
- ✅ Build Docker image
- ✅ Start container

### Langkah 3 — Isi Konfigurasi

Saat installer berjalan, isi file `.env`:

```env
TELEGRAM_BOT_TOKEN=1234567890:ABCdef...
TELEGRAM_CHAT_ID=@yourchannel
OPENROUTER_API_KEY=sk-or-...
```

---

## ⚙️ Konfigurasi Lengkap

Edit file `.env` sesuai kebutuhan:

```env
# ─── Wajib ────────────────────────────────────────────────
TELEGRAM_BOT_TOKEN=your_bot_token
TELEGRAM_CHAT_ID=@your_channel    # atau -100xxxxxxxxxx

OPENROUTER_API_KEY=your_key
# Model gratis:    deepseek/deepseek-r1:free
# Model berbayar:  anthropic/claude-sonnet-4-5
OPENROUTER_MODEL=deepseek/deepseek-r1:free

# ─── Signal ───────────────────────────────────────────────
ENTRY_TIMEFRAME=1h           # 1h atau 30m
MIN_RR_RATIO=2.0
MAX_SIGNALS_PER_DAY=5
MIN_CONFIDENCE_SCORE=60      # 0-100, makin tinggi makin selektif

# ─── Watchlist ────────────────────────────────────────────
WATCHLIST=BTCUSDT,ETHUSDT,BNBUSDT,SOLUSDT,XRPUSDT,AVAXUSDT

# ─── Jadwal (WIB) ─────────────────────────────────────────
BRIEFING_HOUR=7
RECAP_HOUR=21

# ─── Opsional ─────────────────────────────────────────────
CRYPTOPANIC_TOKEN=            # Daftar gratis: cryptopanic.com
NEWS_API_KEY=                 # Daftar gratis: newsapi.org
LOG_LEVEL=INFO
```

---

## 📋 Perintah Sehari-hari

```bash
make logs       # Lihat log real-time
make status     # Cek status container
make restart    # Restart bot (setelah edit .env)
make stop       # Stop bot
make update     # Pull + rebuild + restart
```

### Telegram Bot Commands

| Command | Fungsi |
|---------|--------|
| `/start` | Info bot & jadwal |
| `/news` | Berita crypto sekarang |
| `/recap` | Market recap sekarang |
| `/signal` | Scan signal sekarang |
| `/signal_recap` | Rekap signal hari ini |
| `/status` | Status & statistik bot |
| `/help` | Tips penggunaan |

---

## 💰 Estimasi Biaya

| Komponen | Biaya |
|----------|-------|
| Binance Futures API | **Gratis** |
| Alternative.me F&G | **Gratis** |
| CoinGecko Demo | **Gratis** |
| CryptoPanic | **Gratis** (atau $5/bln untuk full) |
| OpenRouter (deepseek free) | **Gratis** |
| VPS (Contabo/DigitalOcean) | ~$4–6/bulan |
| **Total** | **~$4–6/bulan** |

---

## 📈 Tips Signal Trading

1. **Jangan masuk semua sekaligus** — tunggu harga masuk entry zone
2. **Ambil TP1 dahulu** — lalu pindahkan SL ke entry (posisi risk-free)
3. **Biarkan sisa posisi berjalan** ke TP2/TP3 dengan trailing SL
4. **Max 1-2% modal per trade** — jaga kelangsungan trading
5. **ADX rendah = tidak ada signal** — ini fitur, bukan bug. Market sideways tidak menghasilkan profit konsisten
6. **Konfirmasi manual** — bot memberikan setup, keputusan tetap di tangan trader

---

## 🛡️ Bug yang Sudah Diperbaiki

| # | Bug | Severity |
|---|-----|----------|
| 1 | Incomplete candle — TA dihitung dari candle belum close | 🔴 Critical |
| 2 | Tidak ada ADX filter — signal keluar saat market sideways | 🔴 Critical |
| 3 | R:R formula salah (1.33 bukan 2.0) | 🔴 Critical |
| 4 | Variable shadowing `direction` di database | 🔴 Critical |
| 5 | Dockerfile: agent user tidak bisa baca pip packages | 🔴 Critical |
| 6 | NaN leak di TAResult dari data candle kurang | 🟡 Medium |
| 7 | asyncio.gather tanpa return_exceptions | 🟡 Medium |
| 8 | LLM client tanpa timeout (bisa hang) | 🟡 Medium |
| 9 | pandas-ta konflik numpy 2.x | 🟡 Medium |

---

## 🔧 Development

```bash
# Setup lokal
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Copy .env
cp .env.example .env
# Edit .env dengan API keys kamu

# Jalankan langsung
python main.py
```

---

## 📄 License

MIT License — bebas digunakan dan dimodifikasi.

---

*Built with Python, Telegram Bot API, Binance Futures API, dan OpenRouter AI.*
