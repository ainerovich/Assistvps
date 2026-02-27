"""
AI Assistant Telegram Bot - Главный файл
Голосовые сообщения → GigaChat STT → GigaChat планирование → Ollama генерация кода → Деплой
"""

import os
import asyncio
import logging
import tempfile
import json
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv

# Загружаем .env
load_dotenv(Path(__file__).parent.parent / ".env")

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    BotCommand,
)
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)
from telegram.constants import ParseMode, ChatAction

from gigachat import GigaChatClient
from ollama_coder import OllamaCoder
from context_manager import ContextManager
from deployer import Deployer

# ── Логирование ────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(
            os.getenv("LOG_DIR", "/var/log/ai-assistant") + "/bot.log",
            encoding="utf-8",
        ),
    ],
)
logger = logging.getLogger(__name__)

# ── Конфигурация ───────────────────────────────────────────
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "")
ADMIN_ID = int(os.getenv("TELEGRAM_ADMIN_ID", "0"))
VPS_HOST = os.getenv("VPS_HOST", "localhost")
WEB_PORT = os.getenv("WEB_PORT", "3000")

# ── Инициализация компонентов ──────────────────────────────
gigachat = GigaChatClient()
ollama = OllamaCoder()
context_mgr = ContextManager()
deployer = Deployer()


def is_admin(user_id: int) -> bool:
    """Проверяет является ли пользователь администратором"""
    return ADMIN_ID == 0 or user_id == ADMIN_ID


# ══════════════════════════════════════════════════════════
# КОМАНДЫ
# ══════════════════════════════════════════════════════════

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Приветствие и инструкции"""
    user = update.effective_user

    if not is_admin(user.id):
        await update.message.reply_text("⛔ Доступ запрещён.")
        return

    # Загружаем контекст
    await context_mgr.load_state()
    project = await context_mgr.get_project(user.id)

    welcome = f"""👋 Привет, {user.first_name}!

Я твой AI ассистент для создания сайтов.

🎤 **Как использовать:**
• Отправь голосовое сообщение с задачей
• Или напиши текстом что нужно сделать
• Я создам/изменю код и покажу результат

📋 **Команды:**
/start — это сообщение
/status — статус проекта и сервера
/preview — ссылка на превью
/deploy — задеплоить сайт
/files — список файлов проекта
/reset — начать новый проект
/logs — последние логи

🔧 **Текущий проект:** {project.get('name', 'Новый проект')}
📁 **Файлов:** {len(project.get('files', {}))}

Просто скажи что хочешь создать! 🚀"""

    keyboard = [
        [
            InlineKeyboardButton("📊 Статус", callback_data="status"),
            InlineKeyboardButton("🌐 Превью", callback_data="preview"),
        ],
        [
            InlineKeyboardButton("🚀 Деплой", callback_data="deploy"),
            InlineKeyboardButton("🔄 Сброс", callback_data="reset_confirm"),
        ],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await update.message.reply_text(
        welcome,
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=reply_markup,
    )


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Статус проекта и сервисов"""
    user = update.effective_user
    if not is_admin(user.id):
        return

    project = await context_mgr.get_project(user.id)
    server_status = await deployer.get_server_status(project.get("project_id"))
    ollama_ok = await ollama.is_available()

    status_text = f"""📊 **Статус системы**

🤖 **Ollama:** {"✅ Работает" if ollama_ok else "❌ Недоступна"}
🌐 **Dev сервер:** {"✅ " + server_status.get('url', '') if server_status['running'] else "⏹ Остановлен"}

📁 **Проект:** {project.get('name', 'Без названия')}
📝 **Файлов:** {len(project.get('files', {}))}
🕐 **Обновлён:** {project.get('updated_at', 'никогда')[:16]}

📜 **Последние изменения:**"""

    history = project.get("history", [])[-3:]
    if history:
        for h in reversed(history):
            ts = h.get("timestamp", "")[:16]
            desc = h.get("description", "")[:50]
            status_text += f"\n• {ts}: {desc}"
    else:
        status_text += "\n• Нет изменений"

    await update.message.reply_text(status_text, parse_mode=ParseMode.MARKDOWN)


async def cmd_preview(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ссылка на превью"""
    user = update.effective_user
    if not is_admin(user.id):
        return

    project = await context_mgr.get_project(user.id)
    project_id = project.get("project_id")
    server_status = await deployer.get_server_status(project_id)

    if server_status["running"]:
        url = server_status["url"]
        await update.message.reply_text(
            f"🌐 **Превью доступно:**\n{url}\n\n"
            f"_(Открой в браузере)_",
            parse_mode=ParseMode.MARKDOWN,
        )
    else:
        # Запускаем сервер
        msg = await update.message.reply_text("⏳ Запускаю сервер превью...")
        await context.bot.send_chat_action(update.effective_chat.id, ChatAction.TYPING)

        success, result = await deployer.start_dev_server(project_id)
        if success:
            await msg.edit_text(
                f"✅ **Сервер запущен!**\n\n🌐 {result}\n\n_(Открой в браузере)_",
                parse_mode=ParseMode.MARKDOWN,
            )
        else:
            await msg.edit_text(f"❌ Ошибка запуска сервера:\n{result}")


async def cmd_deploy(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Деплой проекта"""
    user = update.effective_user
    if not is_admin(user.id):
        return

    project = await context_mgr.get_project(user.id)
    project_id = project.get("project_id")

    msg = await update.message.reply_text("🔨 Собираю проект для деплоя...")
    await context.bot.send_chat_action(update.effective_chat.id, ChatAction.TYPING)

    success, result = await deployer.build_and_deploy(project_id)

    if success:
        await msg.edit_text(
            f"🚀 **Задеплоено!**\n\n🌐 {result}\n\n"
            f"Сайт доступен по адресу выше.",
            parse_mode=ParseMode.MARKDOWN,
        )
    else:
        await msg.edit_text(
            f"❌ **Ошибка деплоя:**\n```\n{result[:500]}\n```",
            parse_mode=ParseMode.MARKDOWN,
        )


async def cmd_files(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Список файлов проекта"""
    user = update.effective_user
    if not is_admin(user.id):
        return

    project = await context_mgr.get_project(user.id)
    files = project.get("files", {})

    if not files:
        await update.message.reply_text("📁 Файлов пока нет. Создай что-нибудь!")
        return

    files_text = "📁 **Файлы проекта:**\n\n"
    for path, info in files.items():
        size = info.get("size", 0)
        updated = info.get("updated_at", "")[:16]
        files_text += f"• `{path}` ({size} байт)\n"

    await update.message.reply_text(files_text, parse_mode=ParseMode.MARKDOWN)


async def cmd_reset(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Сброс проекта"""
    keyboard = [
        [
            InlineKeyboardButton("✅ Да, сбросить", callback_data="reset_confirm_yes"),
            InlineKeyboardButton("❌ Отмена", callback_data="reset_cancel"),
        ]
    ]
    await update.message.reply_text(
        "⚠️ Сбросить проект? Все файлы будут удалены.",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def cmd_logs(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Последние логи"""
    user = update.effective_user
    if not is_admin(user.id):
        return

    log_file = Path(os.getenv("LOG_DIR", "/var/log/ai-assistant")) / "bot.log"
    if not log_file.exists():
        await update.message.reply_text("📋 Логов пока нет.")
        return

    with open(log_file) as f:
        lines = f.readlines()[-20:]

    logs_text = "📋 **Последние логи:**\n\n```\n"
    logs_text += "".join(lines[-1000:])  # Лимит символов
    logs_text += "\n```"

    await update.message.reply_text(logs_text[:4000], parse_mode=ParseMode.MARKDOWN)


# ══════════════════════════════════════════════════════════
# ОБРАБОТКА СООБЩЕНИЙ
# ══════════════════════════════════════════════════════════

async def handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка голосовых сообщений"""
    user = update.effective_user
    if not is_admin(user.id):
        return

    msg = await update.message.reply_text("🎤 Распознаю голос...")

    try:
        # Скачиваем голосовое сообщение
        voice = update.message.voice
        voice_file = await context.bot.get_file(voice.file_id)

        with tempfile.NamedTemporaryFile(suffix=".ogg", delete=False) as tmp:
            tmp_path = tmp.name

        await voice_file.download_to_drive(tmp_path)

        # Транскрибируем через GigaChat STT
        text = await gigachat.transcribe_voice(tmp_path)

        # Удаляем временный файл
        Path(tmp_path).unlink(missing_ok=True)

        if not text or text.startswith("["):
            await msg.edit_text(
                f"❓ Не удалось распознать голос.\n\n{text}\n\nПопробуй написать текстом."
            )
            return

        await msg.edit_text(f"🎤 Распознано: _{text}_\n\n⚙️ Обрабатываю...", parse_mode=ParseMode.MARKDOWN)

        # Обрабатываем как текстовое сообщение
        await process_user_request(update, context, text, status_msg=msg)

    except Exception as e:
        logger.error(f"Voice handling error: {e}", exc_info=True)
        await msg.edit_text(f"❌ Ошибка обработки голоса: {e}")


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка текстовых сообщений"""
    user = update.effective_user
    if not is_admin(user.id):
        return

    text = update.message.text
    if text.startswith("/"):
        return  # Команды обрабатываются отдельно

    await process_user_request(update, context, text)


async def process_user_request(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    user_text: str,
    status_msg=None,
):
    """
    Основная логика обработки запроса пользователя:
    1. GigaChat анализирует запрос и создаёт план
    2. Ollama генерирует код
    3. Файлы записываются на диск
    4. Сервер перезапускается
    """
    user = update.effective_user
    chat_id = update.effective_chat.id

    # Показываем статус
    if status_msg:
        await status_msg.edit_text(f"🎤 Распознано: _{user_text}_\n\n🧠 Анализирую задачу...", parse_mode=ParseMode.MARKDOWN)
    else:
        status_msg = await update.message.reply_text("🧠 Анализирую задачу...")

    await context.bot.send_chat_action(chat_id, ChatAction.TYPING)

    try:
        # Загружаем контекст проекта
        project = await context_mgr.get_project(user.id)
        project_summary = project.get_summary()

        # ── Шаг 1: GigaChat планирует задачу ──────────────────
        await status_msg.edit_text("🧠 GigaChat анализирует задачу...")

        plan = await gigachat.plan_task(user_text, project_summary)

        action = plan.get("action", "help")
        user_message = plan.get("user_message", "Понял, работаю...")
        instructions = plan.get("instructions", user_text)

        await status_msg.edit_text(f"💬 {user_message}\n\n⚙️ Генерирую код...")

        # ── Шаг 2: Ollama генерирует код ──────────────────────
        if action in ("create", "modify"):
            # Читаем существующие файлы
            existing_files = await project.get_all_files()

            # Прогресс-колбэк
            async def progress_cb(text: str):
                try:
                    await status_msg.edit_text(text, parse_mode=ParseMode.MARKDOWN)
                except Exception:
                    pass

            # Генерируем файлы
            result = await ollama.generate_with_progress(
                instructions=instructions,
                context=project_summary,
                existing_files=existing_files,
                progress_callback=progress_cb,
            )

            generated_files = result.get("files", {})
            description = result.get("description", "Файлы созданы")

            if not generated_files:
                await status_msg.edit_text(
                    f"⚠️ Ollama не сгенерировала файлы.\n\n"
                    f"Попробуй переформулировать задачу или проверь что Ollama запущена.\n\n"
                    f"Ответ модели: {result.get('raw', '')[:200]}"
                )
                return

            # ── Шаг 3: Записываем файлы ───────────────────────
            await status_msg.edit_text(f"💾 Сохраняю {len(generated_files)} файлов...")

            written = await project.write_files(generated_files)
            await project.add_history("modify", description, written)

            # ── Шаг 4: Инициализируем проект если нужно ───────
            project_id = project.get("project_id")
            await deployer.setup_project(project_id)

            # ── Шаг 5: Перезапускаем сервер ───────────────────
            await status_msg.edit_text("🔄 Перезапускаю сервер...")

            success, url = await deployer.start_dev_server(project_id)

            # ── Финальный ответ ────────────────────────────────
            files_list = "\n".join([f"• `{f}`" for f in written[:10]])
            if len(written) > 10:
                files_list += f"\n• ...и ещё {len(written) - 10} файлов"

            if success:
                final_text = (
                    f"✅ **Готово!**\n\n"
                    f"💬 {user_message}\n\n"
                    f"📁 **Изменены файлы:**\n{files_list}\n\n"
                    f"🌐 **Превью:** {url}\n\n"
                    f"_Открой ссылку чтобы посмотреть результат_"
                )
            else:
                final_text = (
                    f"✅ **Код создан!**\n\n"
                    f"💬 {user_message}\n\n"
                    f"📁 **Файлы:**\n{files_list}\n\n"
                    f"⚠️ Сервер не запустился: {url}\n"
                    f"Используй /preview для запуска"
                )

            keyboard = [
                [
                    InlineKeyboardButton("🌐 Открыть превью", url=url if success else f"http://{VPS_HOST}:{WEB_PORT}"),
                    InlineKeyboardButton("🚀 Деплой", callback_data="deploy"),
                ],
                [
                    InlineKeyboardButton("📁 Файлы", callback_data="files"),
                    InlineKeyboardButton("📊 Статус", callback_data="status"),
                ],
            ]

            await status_msg.edit_text(
                final_text,
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=InlineKeyboardMarkup(keyboard),
            )

        elif action == "deploy":
            await status_msg.edit_text("🚀 Деплою проект...")
            project_id = project.get("project_id")
            success, result_url = await deployer.build_and_deploy(project_id)

            if success:
                await status_msg.edit_text(
                    f"🚀 **Задеплоено!**\n\n🌐 {result_url}",
                    parse_mode=ParseMode.MARKDOWN,
                )
            else:
                await status_msg.edit_text(f"❌ Ошибка деплоя:\n{result_url}")

        elif action == "status":
            await cmd_status(update, context)
            await status_msg.delete()

        else:
            # Просто отвечаем пользователю
            await status_msg.edit_text(
                f"💬 {user_message}",
                parse_mode=ParseMode.MARKDOWN,
            )

    except Exception as e:
        logger.error(f"Process request error: {e}", exc_info=True)
        await status_msg.edit_text(
            f"❌ **Ошибка:**\n{str(e)[:500]}\n\n"
            f"Попробуй ещё раз или проверь /logs",
            parse_mode=ParseMode.MARKDOWN,
        )


# ══════════════════════════════════════════════════════════
# CALLBACK КНОПКИ
# ══════════════════════════════════════════════════════════

async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка нажатий на кнопки"""
    query = update.callback_query
    await query.answer()

    user = update.effective_user
    if not is_admin(user.id):
        return

    data = query.data

    if data == "status":
        await cmd_status(update, context)

    elif data == "preview":
        await cmd_preview(update, context)

    elif data == "deploy":
        await cmd_deploy(update, context)

    elif data == "files":
        await cmd_files(update, context)

    elif data == "reset_confirm":
        keyboard = [
            [
                InlineKeyboardButton("✅ Да, сбросить", callback_data="reset_confirm_yes"),
                InlineKeyboardButton("❌ Отмена", callback_data="reset_cancel"),
            ]
        ]
        await query.edit_message_text(
            "⚠️ Сбросить проект? Все файлы будут удалены.",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

    elif data == "reset_confirm_yes":
        project = await context_mgr.get_project(user.id)
        project_id = project.get("project_id")

        # Останавливаем сервер
        await deployer.stop_server(project_id)

        # Удаляем файлы проекта
        import shutil
        project_dir = Path(os.getenv("PROJECTS_DIR", "/var/ai-assistant/projects")) / project_id
        if project_dir.exists():
            shutil.rmtree(str(project_dir))

        # Сбрасываем контекст
        if user.id in context_mgr._projects:
            del context_mgr._projects[project_id]

        await query.edit_message_text(
            "🔄 Проект сброшен! Начни с нового.\n\nОтправь голосовое или текстовое сообщение с описанием сайта."
        )

    elif data == "reset_cancel":
        await query.edit_message_text("✅ Отмена. Проект сохранён.")


# ══════════════════════════════════════════════════════════
# ЗАПУСК
# ══════════════════════════════════════════════════════════

async def post_init(application: Application):
    """Инициализация после запуска"""
    # Загружаем состояние
    await context_mgr.load_state()

    # Устанавливаем команды бота
    commands = [
        BotCommand("start", "Начало работы"),
        BotCommand("status", "Статус проекта"),
        BotCommand("preview", "Открыть превью"),
        BotCommand("deploy", "Задеплоить сайт"),
        BotCommand("files", "Список файлов"),
        BotCommand("reset", "Сбросить проект"),
        BotCommand("logs", "Последние логи"),
    ]
    await application.bot.set_my_commands(commands)

    logger.info("Bot initialized successfully")

    # Проверяем Ollama
    if await ollama.is_available():
        logger.info(f"Ollama available: {ollama.coder_model}")
    else:
        logger.warning("Ollama not available! Code generation will fail.")


def main():
    if not TELEGRAM_TOKEN:
        logger.error("TELEGRAM_TOKEN not set!")
        return

    logger.info("Starting AI Assistant Bot...")

    app = (
        Application.builder()
        .token(TELEGRAM_TOKEN)
        .post_init(post_init)
        .build()
    )

    # Регистрируем обработчики
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("preview", cmd_preview))
    app.add_handler(CommandHandler("deploy", cmd_deploy))
    app.add_handler(CommandHandler("files", cmd_files))
    app.add_handler(CommandHandler("reset", cmd_reset))
    app.add_handler(CommandHandler("logs", cmd_logs))

    # Голосовые сообщения
    app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, handle_voice))

    # Текстовые сообщения
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))

    # Кнопки
    app.add_handler(CallbackQueryHandler(handle_callback))

    logger.info(f"Bot started. Admin ID: {ADMIN_ID}")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
