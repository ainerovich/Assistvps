"""
Ollama локальная модель для генерации кода
- Генерация файлов проекта (HTML, CSS, JS, TSX, Python)
- Применение правок по инструкциям
- Работа с контекстом проекта
"""

import os
import re
import json
import asyncio
import aiohttp
import logging
from typing import AsyncGenerator, Optional

logger = logging.getLogger(__name__)

OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
CODER_MODEL = os.getenv("OLLAMA_CODER_MODEL", "qwen2.5-coder:7b")
FAST_MODEL = os.getenv("OLLAMA_FAST_MODEL", "phi3:mini")


class OllamaCoder:
    def __init__(self):
        self.host = OLLAMA_HOST
        self.coder_model = CODER_MODEL
        self.fast_model = FAST_MODEL

    async def is_available(self) -> bool:
        """Проверяет доступность Ollama"""
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(f"{self.host}/api/tags", timeout=aiohttp.ClientTimeout(total=5)) as resp:
                    return resp.status == 200
        except Exception:
            return False

    async def generate_stream(
        self,
        prompt: str,
        model: str = None,
        system: str = None,
    ) -> AsyncGenerator[str, None]:
        """Стриминг генерации текста"""
        model = model or self.coder_model
        payload = {
            "model": model,
            "prompt": prompt,
            "stream": True,
            "options": {
                "temperature": 0.1,
                "top_p": 0.9,
                "num_ctx": 8192,
            },
        }
        if system:
            payload["system"] = system

        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{self.host}/api/generate",
                json=payload,
                timeout=aiohttp.ClientTimeout(total=300),
            ) as resp:
                async for line in resp.content:
                    if line:
                        try:
                            data = json.loads(line.decode())
                            if "response" in data:
                                yield data["response"]
                            if data.get("done"):
                                break
                        except json.JSONDecodeError:
                            continue

    async def generate(
        self,
        prompt: str,
        model: str = None,
        system: str = None,
    ) -> str:
        """Полная генерация (без стриминга)"""
        result = []
        async for chunk in self.generate_stream(prompt, model=model, system=system):
            result.append(chunk)
        return "".join(result)

    async def generate_project_files(
        self,
        instructions: str,
        context: dict,
        existing_files: dict = None,
    ) -> dict:
        """
        Генерирует файлы проекта на основе инструкций
        Возвращает словарь {путь_файла: содержимое}
        """
        existing_files = existing_files or {}

        system_prompt = """Ты - опытный full-stack разработчик. 
Ты создаёшь красивые, современные веб-сайты используя Next.js, React, TypeScript и Tailwind CSS.

ПРАВИЛА:
1. Всегда возвращай ПОЛНОЕ содержимое файлов, не сокращай
2. Используй современный дизайн: градиенты, анимации, тени
3. Код должен быть рабочим без ошибок
4. Используй Tailwind CSS классы для стилей
5. Компоненты должны быть адаптивными (mobile-first)
6. Отвечай ТОЛЬКО в формате JSON с файлами

Формат ответа:
{
  "files": {
    "src/app/page.tsx": "полное содержимое файла",
    "src/app/globals.css": "полное содержимое файла",
    "src/components/Header.tsx": "полное содержимое файла"
  },
  "description": "что было сделано"
}"""

        context_str = json.dumps(context, ensure_ascii=False, indent=2)
        existing_str = ""
        if existing_files:
            existing_str = "\n\nСУЩЕСТВУЮЩИЕ ФАЙЛЫ:\n"
            for path, content in existing_files.items():
                existing_str += f"\n--- {path} ---\n{content}\n"

        prompt = f"""ЗАДАЧА: {instructions}

КОНТЕКСТ ПРОЕКТА:
{context_str}
{existing_str}

Создай или обнови файлы проекта. Верни JSON с файлами."""

        try:
            response = await self.generate(prompt, system=system_prompt)
            return self._parse_files_response(response)
        except Exception as e:
            logger.error(f"Code generation error: {e}")
            return {"files": {}, "description": f"Ошибка генерации: {e}"}

    async def apply_changes(
        self,
        user_feedback: str,
        existing_files: dict,
        context: dict,
    ) -> dict:
        """
        Применяет правки пользователя к существующим файлам
        """
        system_prompt = """Ты - разработчик, который вносит точные правки в код.

ПРАВИЛА:
1. Вноси ТОЛЬКО запрошенные изменения
2. Возвращай ПОЛНОЕ содержимое изменённых файлов
3. Не меняй то, что не просили менять
4. Сохраняй существующий стиль кода

Формат ответа:
{
  "files": {
    "путь/к/файлу": "полное новое содержимое"
  },
  "description": "что изменено"
}"""

        files_str = "\n\nТЕКУЩИЕ ФАЙЛЫ:\n"
        for path, content in existing_files.items():
            files_str += f"\n--- {path} ---\n{content}\n"

        prompt = f"""ПРАВКИ ПОЛЬЗОВАТЕЛЯ: {user_feedback}

{files_str}

Внеси правки и верни изменённые файлы в JSON формате."""

        try:
            response = await self.generate(prompt, system=system_prompt)
            return self._parse_files_response(response)
        except Exception as e:
            logger.error(f"Apply changes error: {e}")
            return {"files": {}, "description": f"Ошибка применения правок: {e}"}

    async def generate_with_progress(
        self,
        instructions: str,
        context: dict,
        existing_files: dict = None,
        progress_callback=None,
    ) -> dict:
        """
        Генерация с колбэком прогресса для Telegram
        progress_callback(text: str) - вызывается с промежуточным текстом
        """
        existing_files = existing_files or {}

        system_prompt = """Ты - опытный full-stack разработчик.
Создавай красивые современные веб-сайты на Next.js + TypeScript + Tailwind CSS.

ВАЖНО: Отвечай в формате JSON:
{
  "files": {
    "src/app/page.tsx": "содержимое",
    "src/app/globals.css": "содержимое"
  },
  "description": "что сделано"
}"""

        context_str = json.dumps(context, ensure_ascii=False, indent=2)
        existing_str = ""
        if existing_files:
            existing_str = "\n\nСУЩЕСТВУЮЩИЕ ФАЙЛЫ:\n"
            for path, content in list(existing_files.items())[:5]:  # Лимит файлов
                # Обрезаем большие файлы
                content_preview = content[:3000] + "..." if len(content) > 3000 else content
                existing_str += f"\n--- {path} ---\n{content_preview}\n"

        prompt = f"""ЗАДАЧА: {instructions}

КОНТЕКСТ: {context_str}
{existing_str}

Создай файлы проекта в JSON формате."""

        collected = []
        last_update = 0

        async for chunk in self.generate_stream(prompt, system=system_prompt):
            collected.append(chunk)
            current_len = len(collected)

            # Обновляем прогресс каждые 100 токенов
            if progress_callback and current_len - last_update > 100:
                last_update = current_len
                preview = "".join(collected[-50:])
                await progress_callback(f"⚙️ Генерирую код... ({current_len} токенов)\n`{preview[:100]}...`")

        full_response = "".join(collected)
        return self._parse_files_response(full_response)

    def _parse_files_response(self, response: str) -> dict:
        """Парсит JSON ответ с файлами"""
        try:
            # Ищем JSON в ответе
            json_patterns = [
                r'```json\s*(.*?)\s*```',
                r'```\s*(.*?)\s*```',
                r'(\{.*\})',
            ]

            for pattern in json_patterns:
                match = re.search(pattern, response, re.DOTALL)
                if match:
                    try:
                        data = json.loads(match.group(1))
                        if "files" in data:
                            return data
                    except json.JSONDecodeError:
                        continue

            # Если JSON не найден, пробуем весь ответ
            data = json.loads(response)
            if "files" in data:
                return data

        except Exception as e:
            logger.warning(f"Could not parse JSON response: {e}")

        # Fallback: пробуем извлечь файлы из markdown блоков кода
        files = {}
        file_pattern = r'(?:###?\s+`?([^`\n]+)`?\s*\n)?```(?:\w+)?\s*\n(.*?)```'
        matches = re.findall(file_pattern, response, re.DOTALL)

        for filename, content in matches:
            if filename and content:
                files[filename.strip()] = content.strip()

        if files:
            return {"files": files, "description": "Файлы извлечены из ответа"}

        return {
            "files": {},
            "description": "Не удалось распарсить ответ",
            "raw": response[:500],
        }

    async def quick_answer(self, question: str) -> str:
        """Быстрый ответ на простой вопрос (используем быструю модель)"""
        return await self.generate(question, model=self.fast_model)
