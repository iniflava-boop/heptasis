# ══════════════════════════════════════════════
#  Crypto AI Agent — Makefile
#  Usage: make <command>
# ══════════════════════════════════════════════

.PHONY: help install start stop restart status logs build clean update

# Default: tampilkan help
help:
	@echo ""
	@echo "🤖 Crypto AI Agent — Available Commands"
	@echo "──────────────────────────────────────────"
	@echo "  make install   — Setup pertama kali (install Docker, build, start)"
	@echo "  make start     — Start bot"
	@echo "  make stop      — Stop bot"
	@echo "  make restart   — Restart bot"
	@echo "  make status    — Lihat status container"
	@echo "  make logs      — Tail log realtime (Ctrl+C untuk keluar)"
	@echo "  make build     — Rebuild Docker image (setelah update kode)"
	@echo "  make update    — Pull kode terbaru + rebuild + restart"
	@echo "  make clean     — Hapus container dan image"
	@echo ""

install:
	@bash install.sh

start:
	docker compose up -d
	@echo "✅ Bot started"

stop:
	docker compose stop
	@echo "🔴 Bot stopped"

restart:
	docker compose restart
	@echo "🔄 Bot restarted"

status:
	docker compose ps

logs:
	docker compose logs -f --tail=100

build:
	docker compose build --no-cache

update:
	git pull
	docker compose build --no-cache
	docker compose up -d
	@echo "✅ Updated and restarted"

clean:
	docker compose down --rmi local
	@echo "🧹 Cleaned up"

# Shortcut: lihat log hari ini
logs-today:
	@today=$$(date +%Y-%m-%d); cat logs/agent_$$today.log 2>/dev/null || echo "No log file for today yet"
