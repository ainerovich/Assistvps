# 🤖 VPS AI Assistant

Полноценный AI ассистент для создания сайтов через Telegram.

**Голос → GigaChat STT → GigaChat планирование → Ollama генерация кода → Авто-деплой**

## 🏗️ Архитектура

```
Telegram (голос/текст)
    ↓
GigaChat API (распознавание речи + планирование)
    ↓
Ollama qwen2.5-coder:7b (генерация кода)
    ↓
Файлы на VPS (/var/ai-assistant/projects/)
    ↓
Next.js dev сервер (превью)
    ↓
Nginx (публичный доступ)
```

## 📋 Требования

- VPS: Ubuntu 22.04+, 2 CPU, 4GB RAM, 100GB SSD
- SSH доступ с правами root
- Telegram Bot Token (от [@BotFather](https://t.me/BotFather))
- GigaChat API ключи (от [developers.sber.ru](https://developers.sber.ru/portal/products/gigachat))

## 🚀 Установка (одна команда)

```bash
# 1. Подключись к VPS
ssh root@your-vps-ip

# 2. Скачай и запусти установщик
curl -fsSL https://raw.githubusercontent.com/your-repo/main/install.sh | bash
```

### Или вручную:

```bash
# Клонируй репозиторий
git clone https://github.com/your-repo/vps-ai-assistant.git
cd vps-ai-assistant

# Запусти установщик
chmod +x install.sh
sudo bash install.sh
```

Установщик спросит:
1. **Telegram Bot Token** — создай бота у [@BotFather](https://t.me/BotFather)
2. **GigaChat Client ID** — из личного кабинета Сбера
3. **GigaChat Client Secret** — из личного кабинета Сбера
4. **Твой Telegram ID** — узнай у [@userinfobot](https://t.me/userinfobot)
5. **IP или домен VPS** — например `1.2.3.4` или `mysite.com`

## 📱 Использование

После установки найди своего бота в Telegram и отправь `/start`.

### Команды:
| Команда | Описание |
|---------|----------|
| `/start` | Начало работы |
| `/status` | Статус проекта и сервисов |
| `/preview` | Ссылка на превью сайта |
| `/deploy` | Задеплоить сайт (статическая сборка) |
| `/files` | Список файлов проекта |
| `/reset` | Начать новый проект |
| `/logs` | Последние логи |

### Примеры запросов:
- 🎤 _"Создай лендинг для кофейни с меню и контактами"_
- 🎤 _"Сделай шапку сайта с логотипом и навигацией"_
- 🎤 _"Измени цвет фона на тёмно-синий"_
- 🎤 _"Добавь форму обратной связи"_
- 🎤 _"Задеплой сайт"_

## 🔧 Управление сервисами

```bash
# Статус
systemctl status ai-bot
systemctl status ai-preview
systemctl status ollama

# Перезапуск
systemctl restart ai-bot

# Логи
tail -f /var/log/ai-assistant/bot.log
tail -f /var/log/ai-assistant/bot-error.log

# Логи Ollama
journalctl -u ollama -f
```

## 📁 Структура файлов

```
/opt/ai-assistant/          # Код бота
├── .env                    # Конфигурация
├── venv/                   # Python окружение
├── bot/
│   ├── main.py             # Telegram бот
│   ├── gigachat.py         # GigaChat API
│   ├── ollama_coder.py     # Ollama генерация кода
│   ├── context_manager.py  # Управление контекстом
│   ├── deployer.py         # Деплой проектов
│   └── preview_server.py   # Сервер превью
└── templates/
    └── nextjs/             # Шаблон Next.js

/var/ai-assistant/          # Данные
├── state.json              # Состояние бота
└── projects/
    └── user_123456/        # Проект пользователя
        ├── context.json    # Контекст проекта
        ├── src/            # Исходники
        │   └── app/
        │       ├── page.tsx
        │       └── globals.css
        └── package.json

/var/log/ai-assistant/      # Логи
├── bot.log
└── bot-error.log
```

## 🔑 Получение ключей

### Telegram Bot Token
1. Открой [@BotFather](https://t.me/BotFather) в Telegram
2. Отправь `/newbot`
3. Придумай имя и username для бота
4. Скопируй токен

### GigaChat API
1. Зарегистрируйся на [developers.sber.ru](https://developers.sber.ru)
2. Создай проект → выбери GigaChat API
3. Скопируй Client ID и Client Secret

### Твой Telegram ID
1. Открой [@userinfobot](https://t.me/userinfobot)
2. Отправь любое сообщение
3. Скопируй числовой ID

## 🐛 Решение проблем

### Ollama не отвечает
```bash
systemctl restart ollama
ollama list  # Проверить модели
ollama pull qwen2.5-coder:7b  # Перекачать модель
```

### Бот не отвечает
```bash
tail -f /var/log/ai-assistant/bot-error.log
systemctl restart ai-bot
```

### Сервер превью не запускается
```bash
# Проверить занятые порты
lsof -i :3000
# Убить процесс
kill -9 $(lsof -t -i:3000)
```

### Мало памяти
```bash
# Создать swap файл
fallocate -l 4G /swapfile
chmod 600 /swapfile
mkswap /swapfile
swapon /swapfile
echo '/swapfile none swap sw 0 0' >> /etc/fstab
```

## 🔄 Обновление

```bash
cd /path/to/vps-ai-assistant
git pull
cp -r bot/* /opt/ai-assistant/bot/
systemctl restart ai-bot
```

## 📊 Мониторинг ресурсов

```bash
# CPU и RAM
htop

# Место на диске
df -h

# Размер проектов
du -sh /var/ai-assistant/projects/*
```
