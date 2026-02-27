#!/bin/bash
# Создаёт 4GB swap файл для VPS с 4GB RAM
# Нужен для работы Ollama модели

set -e

if [ "$EUID" -ne 0 ]; then
  echo "Запустите от root: sudo bash setup-swap.sh"
  exit 1
fi

if swapon --show | grep -q /swapfile; then
  echo "Swap уже настроен"
  free -h
  exit 0
fi

echo "Создаю 4GB swap файл..."
fallocate -l 4G /swapfile
chmod 600 /swapfile
mkswap /swapfile
swapon /swapfile

# Добавляем в fstab для автозапуска
if ! grep -q '/swapfile' /etc/fstab; then
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

# Оптимизируем swappiness для сервера
echo 'vm.swappiness=10' >> /etc/sysctl.conf
sysctl -p

echo "Swap настроен!"
free -h
