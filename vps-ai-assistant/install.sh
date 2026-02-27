#!/bin/bash
# ============================================================
# VPS AI Assistant - Full Auto Installer
# Требования: Ubuntu 22.04+, 2 CPU, 4GB RAM, 100GB SSD
# Использование: bash install.sh
# ============================================================

set -e

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

log() { echo -e "${GREEN}[✓]${NC} $1"; }
warn() { echo -e "${YELLOW}[!]${NC} $1"; }
error() { echo -e "${RED}[✗]${NC} $1"; exit 1; }
info() { echo -e "${BLUE}[→]${NC} $1"; }

echo ""
echo "╔══════════════════════════════════════════════════════╗"
echo "║        VPS AI Assistant - Auto Installer             ║"
echo "║  Telegram + GigaChat + Ollama + Auto Deploy          ║"
echo "╚══════════════════════════════════════════════════════╝"
echo ""

# ── Проверка root ──────────────────────────────────────────
if [ "$EUID" -ne 0 ]; then
  error "Запустите от root: sudo bash install.sh"
fi

INSTALL_DIR="/opt/ai-assistant"
DATA_DIR="/var/ai-assistant"
LOG_DIR="/var/log/ai-assistant"
PROJECTS_DIR="/var/ai-assistant/projects"

# ── Конфигурация ───────────────────────────────────────────
echo ""
info "Настройка конфигурации..."
echo ""

read -p "Telegram Bot Token (от @BotFather): " TELEGRAM_TOKEN
read -p "GigaChat Client ID: " GIGACHAT_CLIENT_ID
read -p "GigaChat Client Secret: " GIGACHAT_CLIENT_SECRET
read -p "Ваш Telegram User ID (от @userinfobot): " TELEGRAM_ADMIN_ID
read -p "Домен или IP вашего VPS (например: 1.2.3.4 или mysite.com): " VPS_HOST
read -p "Порт для веб-превью (по умолчанию 3000): " WEB_PORT
WEB_PORT=${WEB_PORT:-3000}

echo ""
log "Конфигурация сохранена"

# ── Обновление системы ─────────────────────────────────────
info "Обновление системы..."
apt-get update -qq
apt-get upgrade -y -qq
apt-get install -y -qq \
  curl wget git unzip \
  python3 python3-pip python3-venv \
  ffmpeg \
  nginx \
  certbot python3-certbot-nginx \
  build-essential \
  supervisor \
  jq \
  lsof \
  htop
log "Система обновлена"

# ── Node.js 20 ─────────────────────────────────────────────
info "Установка Node.js 20..."
if ! command -v node &> /dev/null; then
  curl -fsSL https://deb.nodesource.com/setup_20.x | bash - -qq
  apt-get install -y -qq nodejs
fi
log "Node.js $(node --version) установлен"

# ── Bun ────────────────────────────────────────────────────
info "Установка Bun..."
if ! command -v bun &> /dev/null; then
  curl -fsSL https://bun.sh/install | bash
  export BUN_INSTALL="$HOME/.bun"
  export PATH="$BUN_INSTALL/bin:$PATH"
  echo 'export BUN_INSTALL="$HOME/.bun"' >> /etc/profile.d/bun.sh
  echo 'export PATH="$BUN_INSTALL/bin:$PATH"' >> /etc/profile.d/bun.sh
fi
log "Bun установлен"

# ── Ollama ─────────────────────────────────────────────────
info "Установка Ollama..."
if ! command -v ollama &> /dev/null; then
  curl -fsSL https://ollama.ai/install.sh | sh
fi

# Запуск Ollama как сервис
systemctl enable ollama
systemctl start ollama
sleep 3

log "Ollama установлена"

# ── Скачивание моделей ─────────────────────────────────────
info "Скачивание моделей (это займёт время, ~4GB)..."
echo ""
warn "Скачиваем qwen2.5-coder:7b - лучшая модель для кода на 4GB RAM"

# Запуск в фоне с прогрессом
ollama pull qwen2.5-coder:7b &
PULL_PID=$!

# Показываем прогресс
while kill -0 $PULL_PID 2>/dev/null; do
  echo -n "."
  sleep 5
done
echo ""

# Также скачиваем маленькую модель для быстрых ответов
info "Скачиваем phi3:mini для быстрых ответов..."
ollama pull phi3:mini &
PULL_PID2=$!
while kill -0 $PULL_PID2 2>/dev/null; do
  echo -n "."
  sleep 5
done
echo ""

log "Модели скачаны"

# ── Python окружение ───────────────────────────────────────
info "Настройка Python окружения..."
mkdir -p $INSTALL_DIR
python3 -m venv $INSTALL_DIR/venv
source $INSTALL_DIR/venv/bin/activate

pip install -q --upgrade pip
pip install -q \
  python-telegram-bot==20.7 \
  aiohttp \
  aiofiles \
  requests \
  pydub \
  SpeechRecognition \
  openai \
  python-dotenv \
  watchdog \
  psutil \
  httpx \
  fastapi \
  uvicorn \
  websockets

log "Python окружение готово"

# ── Создание директорий ────────────────────────────────────
mkdir -p $DATA_DIR
mkdir -p $LOG_DIR
mkdir -p $PROJECTS_DIR
mkdir -p $INSTALL_DIR/bot
mkdir -p $INSTALL_DIR/templates

log "Директории созданы"

# ── Конфигурационный файл ──────────────────────────────────
cat > $INSTALL_DIR/.env << EOF
# Telegram
TELEGRAM_TOKEN=$TELEGRAM_TOKEN
TELEGRAM_ADMIN_ID=$TELEGRAM_ADMIN_ID

# GigaChat
GIGACHAT_CLIENT_ID=$GIGACHAT_CLIENT_ID
GIGACHAT_CLIENT_SECRET=$GIGACHAT_CLIENT_SECRET

# Ollama
OLLAMA_HOST=http://localhost:11434
OLLAMA_CODER_MODEL=qwen2.5-coder:7b
OLLAMA_FAST_MODEL=phi3:mini

# Пути
INSTALL_DIR=$INSTALL_DIR
DATA_DIR=$DATA_DIR
PROJECTS_DIR=$PROJECTS_DIR
LOG_DIR=$LOG_DIR

# Веб
VPS_HOST=$VPS_HOST
WEB_PORT=$WEB_PORT
EOF

log "Конфигурация записана в $INSTALL_DIR/.env"

# ── Копирование файлов бота ────────────────────────────────
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

cp -r $SCRIPT_DIR/bot/* $INSTALL_DIR/bot/
cp -r $SCRIPT_DIR/templates/* $INSTALL_DIR/templates/ 2>/dev/null || true

log "Файлы бота скопированы"

# ── Nginx конфигурация ─────────────────────────────────────
info "Настройка Nginx..."
cat > /etc/nginx/sites-available/ai-assistant << EOF
server {
    listen 80;
    server_name $VPS_HOST;

    # Веб-превью проектов
    location /preview/ {
        proxy_pass http://localhost:$WEB_PORT/;
        proxy_http_version 1.1;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection 'upgrade';
        proxy_set_header Host \$host;
        proxy_cache_bypass \$http_upgrade;
    }

    # API статус
    location /api/ {
        proxy_pass http://localhost:8080/;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
    }

    # Статика проектов
    location / {
        root $PROJECTS_DIR/current/out;
        try_files \$uri \$uri/ /index.html;
    }
}
EOF

ln -sf /etc/nginx/sites-available/ai-assistant /etc/nginx/sites-enabled/
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl reload nginx

log "Nginx настроен"

# ── Systemd сервисы ────────────────────────────────────────
info "Создание systemd сервисов..."

# Сервис Telegram бота
cat > /etc/systemd/system/ai-bot.service << EOF
[Unit]
Description=AI Assistant Telegram Bot
After=network.target ollama.service
Wants=ollama.service

[Service]
Type=simple
User=root
WorkingDirectory=$INSTALL_DIR
EnvironmentFile=$INSTALL_DIR/.env
ExecStart=$INSTALL_DIR/venv/bin/python3 $INSTALL_DIR/bot/main.py
Restart=always
RestartSec=10
StandardOutput=append:$LOG_DIR/bot.log
StandardError=append:$LOG_DIR/bot-error.log

[Install]
WantedBy=multi-user.target
EOF

# Сервис веб-превью
cat > /etc/systemd/system/ai-preview.service << EOF
[Unit]
Description=AI Assistant Web Preview Server
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=$INSTALL_DIR
EnvironmentFile=$INSTALL_DIR/.env
ExecStart=$INSTALL_DIR/venv/bin/python3 $INSTALL_DIR/bot/preview_server.py
Restart=always
RestartSec=5
StandardOutput=append:$LOG_DIR/preview.log
StandardError=append:$LOG_DIR/preview-error.log

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable ai-bot ai-preview
systemctl start ai-preview
systemctl start ai-bot

log "Сервисы запущены"

# ── Финальная проверка ─────────────────────────────────────
echo ""
echo "╔══════════════════════════════════════════════════════╗"
echo "║              УСТАНОВКА ЗАВЕРШЕНА! 🎉                 ║"
echo "╚══════════════════════════════════════════════════════╝"
echo ""
log "Ollama: $(systemctl is-active ollama)"
log "AI Bot: $(systemctl is-active ai-bot)"
log "Preview: $(systemctl is-active ai-preview)"
log "Nginx: $(systemctl is-active nginx)"
echo ""
info "Логи бота: tail -f $LOG_DIR/bot.log"
info "Логи ошибок: tail -f $LOG_DIR/bot-error.log"
info "Превью сайта: http://$VPS_HOST"
echo ""
warn "Найдите вашего бота в Telegram и отправьте /start"
echo ""
