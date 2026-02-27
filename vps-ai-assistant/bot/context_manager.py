"""
Менеджер контекста проекта
- Сохраняет/загружает состояние проекта в JSON файл
- Хранит историю изменений
- Управляет файлами проекта на диске
"""

import os
import json
import asyncio
import aiofiles
import logging
import shutil
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

DATA_DIR = os.getenv("DATA_DIR", "/var/ai-assistant")
PROJECTS_DIR = os.getenv("PROJECTS_DIR", "/var/ai-assistant/projects")


class ProjectContext:
    """Контекст одного проекта"""

    def __init__(self, project_id: str):
        self.project_id = project_id
        self.project_dir = Path(PROJECTS_DIR) / project_id
        self.context_file = self.project_dir / "context.json"
        self.files_dir = self.project_dir / "src"
        self._data = {}

    async def load(self):
        """Загружает контекст из файла"""
        self.project_dir.mkdir(parents=True, exist_ok=True)
        self.files_dir.mkdir(parents=True, exist_ok=True)

        if self.context_file.exists():
            async with aiofiles.open(self.context_file, "r", encoding="utf-8") as f:
                content = await f.read()
                self._data = json.loads(content)
        else:
            self._data = {
                "project_id": self.project_id,
                "name": "Мой сайт",
                "description": "",
                "created_at": datetime.now().isoformat(),
                "updated_at": datetime.now().isoformat(),
                "history": [],
                "files": {},
                "tech_stack": "Next.js + TypeScript + Tailwind CSS",
                "status": "new",
                "deploy_url": "",
            }
            await self.save()

        return self._data

    async def save(self):
        """Сохраняет контекст в файл"""
        self._data["updated_at"] = datetime.now().isoformat()
        self.project_dir.mkdir(parents=True, exist_ok=True)

        async with aiofiles.open(self.context_file, "w", encoding="utf-8") as f:
            await f.write(json.dumps(self._data, ensure_ascii=False, indent=2))

    def get(self, key: str, default=None):
        return self._data.get(key, default)

    def set(self, key: str, value):
        self._data[key] = value

    async def add_history(self, action: str, description: str, files_changed: list = None):
        """Добавляет запись в историю изменений"""
        entry = {
            "timestamp": datetime.now().isoformat(),
            "action": action,
            "description": description,
            "files_changed": files_changed or [],
        }
        if "history" not in self._data:
            self._data["history"] = []
        self._data["history"].append(entry)
        # Храним только последние 50 записей
        self._data["history"] = self._data["history"][-50:]
        await self.save()

    async def write_files(self, files: dict) -> list:
        """
        Записывает файлы проекта на диск
        files: {путь: содержимое}
        Возвращает список записанных файлов
        """
        written = []
        for file_path, content in files.items():
            # Безопасный путь (не выходим за пределы проекта)
            safe_path = self.project_dir / file_path.lstrip("/")
            safe_path.parent.mkdir(parents=True, exist_ok=True)

            async with aiofiles.open(safe_path, "w", encoding="utf-8") as f:
                await f.write(content)

            # Обновляем в контексте
            if "files" not in self._data:
                self._data["files"] = {}
            self._data["files"][file_path] = {
                "path": file_path,
                "size": len(content),
                "updated_at": datetime.now().isoformat(),
            }
            written.append(file_path)

        await self.save()
        return written

    async def read_files(self, file_paths: list = None) -> dict:
        """
        Читает файлы проекта с диска
        Если file_paths не указан - читает все файлы
        """
        result = {}
        if file_paths is None:
            # Читаем все файлы из контекста
            file_paths = list(self._data.get("files", {}).keys())

        for file_path in file_paths:
            full_path = self.project_dir / file_path.lstrip("/")
            if full_path.exists():
                async with aiofiles.open(full_path, "r", encoding="utf-8") as f:
                    result[file_path] = await f.read()

        return result

    async def get_all_files(self) -> dict:
        """Возвращает все файлы проекта"""
        return await self.read_files()

    def get_summary(self) -> dict:
        """Краткая сводка проекта для передачи в AI"""
        return {
            "project_id": self._data.get("project_id"),
            "name": self._data.get("name"),
            "description": self._data.get("description"),
            "tech_stack": self._data.get("tech_stack"),
            "status": self._data.get("status"),
            "files_count": len(self._data.get("files", {})),
            "files_list": list(self._data.get("files", {}).keys()),
            "last_changes": self._data.get("history", [])[-3:],
            "deploy_url": self._data.get("deploy_url"),
        }


class ContextManager:
    """Глобальный менеджер контекстов для всех пользователей"""

    def __init__(self):
        self._projects: dict[str, ProjectContext] = {}
        self._user_projects: dict[int, str] = {}  # user_id -> project_id
        self._state_file = Path(DATA_DIR) / "state.json"

    async def load_state(self):
        """Загружает состояние из файла"""
        Path(DATA_DIR).mkdir(parents=True, exist_ok=True)
        if self._state_file.exists():
            async with aiofiles.open(self._state_file, "r") as f:
                state = json.loads(await f.read())
                self._user_projects = {int(k): v for k, v in state.get("user_projects", {}).items()}

    async def save_state(self):
        """Сохраняет состояние в файл"""
        state = {"user_projects": self._user_projects}
        async with aiofiles.open(self._state_file, "w") as f:
            await f.write(json.dumps(state, indent=2))

    async def get_project(self, user_id: int) -> ProjectContext:
        """Получает или создаёт проект для пользователя"""
        if user_id not in self._user_projects:
            project_id = f"user_{user_id}"
            self._user_projects[user_id] = project_id
            await self.save_state()

        project_id = self._user_projects[user_id]

        if project_id not in self._projects:
            project = ProjectContext(project_id)
            await project.load()
            self._projects[project_id] = project

        return self._projects[project_id]

    async def switch_project(self, user_id: int, project_id: str) -> ProjectContext:
        """Переключает пользователя на другой проект"""
        self._user_projects[user_id] = project_id
        await self.save_state()
        return await self.get_project(user_id)

    async def list_projects(self, user_id: int) -> list:
        """Список проектов пользователя"""
        projects_path = Path(PROJECTS_DIR)
        if not projects_path.exists():
            return []

        projects = []
        prefix = f"user_{user_id}"
        for d in projects_path.iterdir():
            if d.is_dir() and d.name.startswith(prefix):
                ctx_file = d / "context.json"
                if ctx_file.exists():
                    async with aiofiles.open(ctx_file, "r") as f:
                        data = json.loads(await f.read())
                        projects.append({
                            "id": d.name,
                            "name": data.get("name", d.name),
                            "updated_at": data.get("updated_at"),
                        })

        return sorted(projects, key=lambda x: x.get("updated_at", ""), reverse=True)
