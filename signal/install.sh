#!/bin/bash
# ═══════════════════════════════════════════════════════════════════════════════
#  CRYPTO AI AGENT — VPS SETUP SCRIPT
#  Jalankan: bash install.sh
#  Tested on: Ubuntu 22.04 / Debian 12
# ═══════════════════════════════════════════════════════════════════════════════

set -e  # Stop jika ada error

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'
info()    { echo -e "${BLUE}[INFO]${NC} $1"; }
success() { echo -e "${GREEN}[OK]${NC} $1"; }
warn()    { echo -e "${YELLOW}[WARN]${NC} $1"; }
error()   { echo -e "${RED}[ERROR]${NC} $1"; exit 1; }

echo ""
echo "╔══════════════════════════════════════╗"
echo "║   🤖 Crypto AI Agent — VPS Setup    ║"
echo "╚══════════════════════════════════════╝"
echo ""

# ── 1. Check OS ───────────────────────────────────────────────────────────────
info "Checking system..."
if [[ "$EUID" -eq 0 ]]; then
    warn "Running as root. Recommended: run as non-root user."
fi

# ── 2. Install Docker jika belum ada ─────────────────────────────────────────
if ! command -v docker &>/dev/null; then
    info "Installing Docker..."
    curl -fsSL https://get.docker.com | sh
    sudo usermod -aG docker "$USER"
    success "Docker installed"
    warn "Docker group baru ditambahkan. Script akan lanjut menggunakan sudo untuk sesi ini."
    # Gunakan sg agar docker command bisa jalan tanpa re-login
    DOCKER_CMD="sudo docker"
else
    success "Docker already installed ($(docker --version))"
fi

# ── 3. Install Docker Compose plugin jika belum ada ──────────────────────────
if ! docker compose version &>/dev/null 2>&1; then
    info "Installing Docker Compose plugin..."
    sudo apt-get install -y docker-compose-plugin 2>/dev/null || \
    sudo curl -SL "https://github.com/docker/compose/releases/latest/download/docker-compose-$(uname -s)-$(uname -m)" \
        -o /usr/local/bin/docker-compose && sudo chmod +x /usr/local/bin/docker-compose
    success "Docker Compose installed"
else
    success "Docker Compose already available"
fi

# ── 4. Setup .env ─────────────────────────────────────────────────────────────
if [ ! -f .env ]; then
    if [ -f .env.example ]; then
        cp .env.example .env
        info "File .env dibuat dari .env.example"
    else
        error ".env.example tidak ditemukan. Pastikan kamu ada di folder project."
    fi

    echo ""
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    warn "⚠️  Isi file .env sebelum menjalankan bot!"
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo ""
    read -p "Buka .env sekarang untuk diedit? (y/n): " edit_env
    if [[ "$edit_env" == "y" ]]; then
        ${EDITOR:-nano} .env
    fi
else
    success ".env sudah ada"
fi

# ── 5. Validasi env yang wajib ────────────────────────────────────────────────
info "Validating required env vars..."
required_vars=("TELEGRAM_BOT_TOKEN" "TELEGRAM_CHAT_ID" "OPENROUTER_API_KEY")
missing=0
for var in "${required_vars[@]}"; do
    val=$(grep "^${var}=" .env | cut -d'=' -f2 | tr -d ' ')
    if [[ -z "$val" || "$val" == "your_"* ]]; then
        warn "Missing: $var"
        missing=$((missing + 1))
    fi
done

if [[ $missing -gt 0 ]]; then
    error "$missing required env var(s) belum diisi. Edit file .env terlebih dahulu."
fi
success "All required env vars set"

# ── 6. Buat direktori ─────────────────────────────────────────────────────────
mkdir -p data logs
success "Directories ready (data/, logs/)"

# ── 7. Build & Start ──────────────────────────────────────────────────────────
info "Building Docker image (pertama kali butuh beberapa menit)..."
${DOCKER_CMD:-docker} compose build --no-cache

info "Starting crypto-agent..."
${DOCKER_CMD:-docker} compose up -d

sleep 3

# ── 8. Verify ─────────────────────────────────────────────────────────────────
if ${DOCKER_CMD:-docker} compose ps | grep -q "running\|Up"; then
    echo ""
    echo "╔══════════════════════════════════════════╗"
    echo "║  ✅ Crypto AI Agent RUNNING!             ║"
    echo "╠══════════════════════════════════════════╣"
    echo "║  Useful commands:                        ║"
    echo "║  make logs    — lihat log realtime       ║"
    echo "║  make stop    — stop bot                 ║"
    echo "║  make restart — restart bot              ║"
    echo "║  make status  — cek status               ║"
    echo "╚══════════════════════════════════════════╝"
    echo ""
    info "Lihat log dengan: docker compose logs -f"
else
    error "Container gagal start. Cek log: docker compose logs"
fi
