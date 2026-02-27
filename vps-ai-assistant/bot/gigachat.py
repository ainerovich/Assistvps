"""
GigaChat API интеграция
- Авторизация через OAuth2
- Транскрипция голосовых сообщений (STT)
- Планирование задач и общение
"""

import os
import base64
import asyncio
import aiohttp
import aiofiles
import logging
import time
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

GIGACHAT_AUTH_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
GIGACHAT_API_URL = "https://gigachat.devices.sberbank.ru/api/v1"
GIGACHAT_STT_URL = "https://smartspeech.sber.ru/rest/v1/speech:recognize"
GIGACHAT_STT_AUTH_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"


class GigaChatClient:
    def __init__(self):
        self.client_id = os.getenv("GIGACHAT_CLIENT_ID", "")
        self.client_secret = os.getenv("GIGACHAT_CLIENT_SECRET", "")
        self._token: Optional[str] = None
        self._token_expires: float = 0
        self._stt_token: Optional[str] = None
        self._stt_token_expires: float = 0

    def _make_auth_header(self) -> str:
        """Создаёт Basic Auth заголовок для GigaChat"""
        credentials = f"{self.client_id}:{self.client_secret}"
        encoded = base64.b64encode(credentials.encode()).decode()
        return f"Basic {encoded}"

    async def _get_token(self) -> str:
        """Получает или обновляет токен доступа"""
        if self._token and time.time() < self._token_expires - 60:
            return self._token

        import uuid
        headers = {
            "Authorization": self._make_auth_header(),
            "RqUID": str(uuid.uuid4()),
            "Content-Type": "application/x-www-form-urlencoded",
        }
        data = {"scope": "GIGACHAT_API_PERS"}

        # Отключаем проверку SSL для Сбера (их сертификат самоподписанный)
        connector = aiohttp.TCPConnector(ssl=False)
        async with aiohttp.ClientSession(connector=connector) as session:
            async with session.post(
                GIGACHAT_AUTH_URL, headers=headers, data=data
            ) as resp:
                if resp.status != 200:
                    text = await resp.text()
                    raise Exception(f"GigaChat auth failed: {resp.status} - {text}")
                result = await resp.json()
                self._token = result["access_token"]
                self._token_expires = result.get("expires_at", time.time() + 1800) / 1000
                return self._token

    async def _get_stt_token(self) -> str:
        """Получает токен для SmartSpeech STT"""
        if self._stt_token and time.time() < self._stt_token_expires - 60:
            return self._stt_token

        import uuid
        headers = {
            "Authorization": self._make_auth_header(),
            "RqUID": str(uuid.uuid4()),
            "Content-Type": "application/x-www-form-urlencoded",
        }
        data = {"scope": "SALUTE_SPEECH_PERS"}

        connector = aiohttp.TCPConnector(ssl=False)
        async with aiohttp.ClientSession(connector=connector) as session:
            async with session.post(
                GIGACHAT_STT_AUTH_URL, headers=headers, data=data
            ) as resp:
                if resp.status != 200:
                    # Fallback: используем основной токен
                    return await self._get_token()
                result = await resp.json()
                self._stt_token = result["access_token"]
                self._stt_token_expires = result.get("expires_at", time.time() + 1800) / 1000
                return self._stt_token

    async def transcribe_voice(self, audio_path: str) -> str:
        """
        Транскрибирует голосовое сообщение через SmartSpeech API
        Поддерживает OGG (Telegram), MP3, WAV
        """
        try:
            # Конвертируем OGG в WAV если нужно
            wav_path = audio_path
            if audio_path.endswith(".ogg") or audio_path.endswith(".oga"):
                wav_path = audio_path.replace(".ogg", ".wav").replace(".oga", ".wav")
                await self._convert_audio(audio_path, wav_path)

            token = await self._get_stt_token()

            async with aiofiles.open(wav_path, "rb") as f:
                audio_data = await f.read()

            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type": "audio/x-pcm;bit=16;rate=16000",
            }

            # Пробуем SmartSpeech
            connector = aiohttp.TCPConnector(ssl=False)
            async with aiohttp.ClientSession(connector=connector) as session:
                async with session.post(
                    GIGACHAT_STT_URL,
                    headers=headers,
                    data=audio_data,
                ) as resp:
                    if resp.status == 200:
                        result = await resp.json()
                        text = result.get("result", [""])[0]
                        if text:
                            return text

            # Fallback: используем whisper через Ollama если SmartSpeech не сработал
            return await self._transcribe_with_whisper(wav_path)

        except Exception as e:
            logger.error(f"Transcription error: {e}")
            # Последний fallback
            return await self._transcribe_with_whisper(audio_path)

    async def _convert_audio(self, input_path: str, output_path: str):
        """Конвертирует аудио через ffmpeg"""
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-i", input_path,
            "-ar", "16000", "-ac", "1", "-f", "wav",
            output_path, "-y", "-loglevel", "quiet",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await proc.communicate()

    async def _transcribe_with_whisper(self, audio_path: str) -> str:
        """Транскрипция через whisper (если установлен) или возвращает заглушку"""
        try:
            import speech_recognition as sr
            recognizer = sr.Recognizer()

            # Конвертируем в WAV если нужно
            wav_path = audio_path
            if not audio_path.endswith(".wav"):
                wav_path = audio_path + ".wav"
                await self._convert_audio(audio_path, wav_path)

            with sr.AudioFile(wav_path) as source:
                audio = recognizer.record(source)

            # Пробуем Google STT (бесплатно, без ключа)
            text = recognizer.recognize_google(audio, language="ru-RU")
            return text
        except Exception as e:
            logger.error(f"Whisper fallback failed: {e}")
            return "[Не удалось распознать голос. Напишите текстом.]"

    async def chat(
        self,
        messages: list,
        system_prompt: str = None,
        temperature: float = 0.7,
    ) -> str:
        """
        Отправляет сообщение в GigaChat и получает ответ
        messages: [{"role": "user/assistant", "content": "..."}]
        """
        token = await self._get_token()

        full_messages = []
        if system_prompt:
            full_messages.append({"role": "system", "content": system_prompt})
        full_messages.extend(messages)

        payload = {
            "model": "GigaChat",
            "messages": full_messages,
            "temperature": temperature,
            "max_tokens": 2048,
        }

        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

        connector = aiohttp.TCPConnector(ssl=False)
        async with aiohttp.ClientSession(connector=connector) as session:
            async with session.post(
                f"{GIGACHAT_API_URL}/chat/completions",
                headers=headers,
                json=payload,
            ) as resp:
                if resp.status != 200:
                    text = await resp.text()
                    raise Exception(f"GigaChat API error: {resp.status} - {text}")
                result = await resp.json()
                return result["choices"][0]["message"]["content"]

    async def plan_task(self, user_request: str, context: dict) -> dict:
        """
        Анализирует запрос пользователя и создаёт план действий
        Возвращает структурированный план для Ollama
        """
        system_prompt = """Ты - AI ассистент для разработки веб-сайтов. 
Твоя задача - анализировать запросы пользователя и создавать чёткий план действий.

Отвечай ТОЛЬКО в формате JSON:
{
  "action": "create|modify|deploy|status|help",
  "description": "краткое описание что нужно сделать",
  "files_to_create": ["список файлов для создания"],
  "files_to_modify": ["список файлов для изменения"],
  "instructions": "детальные инструкции для кодера",
  "user_message": "дружелюбный ответ пользователю на русском"
}

Текущий контекст проекта:
""" + str(context)

        messages = [{"role": "user", "content": user_request}]

        try:
            response = await self.chat(messages, system_prompt=system_prompt, temperature=0.3)
            # Извлекаем JSON из ответа
            import json
            import re
            json_match = re.search(r'\{.*\}', response, re.DOTALL)
            if json_match:
                return json.loads(json_match.group())
            return {
                "action": "help",
                "description": response,
                "files_to_create": [],
                "files_to_modify": [],
                "instructions": response,
                "user_message": response,
            }
        except Exception as e:
            logger.error(f"Plan task error: {e}")
            return {
                "action": "help",
                "description": "Ошибка планирования",
                "files_to_create": [],
                "files_to_modify": [],
                "instructions": user_request,
                "user_message": f"Понял задачу: {user_request}. Начинаю работу...",
            }
