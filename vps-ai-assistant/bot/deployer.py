"""
Деплоер проектов
- Копирует шаблон Next.js
- Устанавливает зависимости
- Запускает dev/build сервер
- Управляет портами
"""

import os
import asyncio
import logging
import shutil
import json
import signal
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

INSTALL_DIR = os.getenv("INSTALL_DIR", "/opt/ai-assistant")
PROJECTS_DIR = os.getenv("PROJECTS_DIR", "/var/ai-assistant/projects")
WEB_PORT = int(os.getenv("WEB_PORT", "3000"))
VPS_HOST = os.getenv("VPS_HOST", "localhost")

# Шаблон Next.js проекта
NEXTJS_TEMPLATE = Path(INSTALL_DIR) / "templates" / "nextjs"

# Активные серверы {project_id: process}
_running_servers: dict = {}


class Deployer:
    def __init__(self):
        self.projects_dir = Path(PROJECTS_DIR)
        self.template_dir = NEXTJS_TEMPLATE

    async def setup_project(self, project_id: str) -> bool:
        """
        Инициализирует Next.js проект если его нет
        Копирует шаблон и устанавливает зависимости
        """
        project_dir = self.projects_dir / project_id

        # Проверяем есть ли уже package.json
        if (project_dir / "package.json").exists():
            return True

        try:
            # Копируем шаблон
            if self.template_dir.exists():
                shutil.copytree(str(self.template_dir), str(project_dir), dirs_exist_ok=True)
            else:
                # Создаём минимальный Next.js проект
                await self._create_minimal_project(project_dir)

            # Устанавливаем зависимости
            logger.info(f"Installing dependencies for {project_id}...")
            proc = await asyncio.create_subprocess_exec(
                "bun", "install",
                cwd=str(project_dir),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=120)

            if proc.returncode != 0:
                logger.error(f"bun install failed: {stderr.decode()}")
                return False

            logger.info(f"Project {project_id} setup complete")
            return True

        except Exception as e:
            logger.error(f"Setup project error: {e}")
            return False

    async def _create_minimal_project(self, project_dir: Path):
        """Создаёт минимальный Next.js проект без шаблона"""
        project_dir.mkdir(parents=True, exist_ok=True)

        # package.json
        package_json = {
            "name": project_dir.name,
            "version": "0.1.0",
            "private": True,
            "scripts": {
                "dev": "next dev",
                "build": "next build",
                "start": "next start",
                "lint": "eslint .",
                "typecheck": "tsc --noEmit"
            },
            "dependencies": {
                "next": "^14.0.0",
                "react": "^18.2.0",
                "react-dom": "^18.2.0"
            },
            "devDependencies": {
                "typescript": "^5.0.0",
                "@types/node": "^20.0.0",
                "@types/react": "^18.2.0",
                "@types/react-dom": "^18.2.0",
                "tailwindcss": "^3.4.0",
                "autoprefixer": "^10.4.0",
                "postcss": "^8.4.0",
                "eslint": "^8.0.0",
                "eslint-config-next": "^14.0.0"
            }
        }

        with open(project_dir / "package.json", "w") as f:
            json.dump(package_json, f, indent=2)

        # tsconfig.json
        tsconfig = {
            "compilerOptions": {
                "target": "es5",
                "lib": ["dom", "dom.iterable", "esnext"],
                "allowJs": True,
                "skipLibCheck": True,
                "strict": True,
                "noEmit": True,
                "esModuleInterop": True,
                "module": "esnext",
                "moduleResolution": "bundler",
                "resolveJsonModule": True,
                "isolatedModules": True,
                "jsx": "preserve",
                "incremental": True,
                "plugins": [{"name": "next"}],
                "paths": {"@/*": ["./src/*"]}
            },
            "include": ["next-env.d.ts", "**/*.ts", "**/*.tsx", ".next/types/**/*.ts"],
            "exclude": ["node_modules"]
        }

        with open(project_dir / "tsconfig.json", "w") as f:
            json.dump(tsconfig, f, indent=2)

        # next.config.js
        (project_dir / "next.config.js").write_text(
            "/** @type {import('next').NextConfig} */\n"
            "const nextConfig = {};\n"
            "module.exports = nextConfig;\n"
        )

        # tailwind.config.js
        (project_dir / "tailwind.config.js").write_text(
            "/** @type {import('tailwindcss').Config} */\n"
            "module.exports = {\n"
            "  content: ['./src/**/*.{js,ts,jsx,tsx,mdx}'],\n"
            "  theme: { extend: {} },\n"
            "  plugins: [],\n"
        )

        # postcss.config.js
        (project_dir / "postcss.config.js").write_text(
            "module.exports = {\n"
            "  plugins: { tailwindcss: {}, autoprefixer: {} },\n"
            "};\n"
        )

        # Базовые файлы src
        src_app = project_dir / "src" / "app"
        src_app.mkdir(parents=True, exist_ok=True)

        (src_app / "globals.css").write_text(
            "@tailwind base;\n@tailwind components;\n@tailwind utilities;\n"
        )

        (src_app / "layout.tsx").write_text(
            'import "./globals.css";\n\n'
            'export default function RootLayout({ children }: { children: React.ReactNode }) {\n'
            '  return (\n'
            '    <html lang="ru">\n'
            '      <body>{children}</body>\n'
            '    </html>\n'
            '  );\n'
            '}\n'
        )

        (src_app / "page.tsx").write_text(
            'export default function Home() {\n'
            '  return (\n'
            '    <main className="min-h-screen bg-gray-900 text-white flex items-center justify-center">\n'
            '      <h1 className="text-4xl font-bold">Мой сайт</h1>\n'
            '    </main>\n'
            '  );\n'
            '}\n'
        )

    async def start_dev_server(self, project_id: str, port: int = None) -> tuple[bool, str]:
        """
        Запускает Next.js dev сервер для проекта
        Возвращает (успех, url)
        """
        port = port or WEB_PORT
        project_dir = self.projects_dir / project_id

        if not (project_dir / "package.json").exists():
            await self.setup_project(project_id)

        # Останавливаем предыдущий сервер если есть
        await self.stop_server(project_id)

        try:
            env = os.environ.copy()
            env["PORT"] = str(port)

            proc = await asyncio.create_subprocess_exec(
                "bun", "run", "dev", "--port", str(port),
                cwd=str(project_dir),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
            )

            _running_servers[project_id] = proc

            # Ждём запуска (ищем "ready" в выводе)
            ready = False
            for _ in range(30):  # 30 секунд
                await asyncio.sleep(1)
                if proc.returncode is not None:
                    break
                # Проверяем порт
                if await self._check_port(port):
                    ready = True
                    break

            if ready:
                url = f"http://{VPS_HOST}:{port}"
                logger.info(f"Dev server started: {url}")
                return True, url
            else:
                return False, "Сервер не запустился за 30 секунд"

        except Exception as e:
            logger.error(f"Start server error: {e}")
            return False, str(e)

    async def stop_server(self, project_id: str):
        """Останавливает сервер проекта"""
        if project_id in _running_servers:
            proc = _running_servers[project_id]
            try:
                proc.terminate()
                await asyncio.wait_for(proc.wait(), timeout=5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
            del _running_servers[project_id]

    async def build_and_deploy(self, project_id: str) -> tuple[bool, str]:
        """
        Собирает проект и деплоит как статику
        Возвращает (успех, url)
        """
        project_dir = self.projects_dir / project_id

        if not (project_dir / "package.json").exists():
            return False, "Проект не инициализирован"

        try:
            # Добавляем output: 'export' в next.config.js для статики
            await self._enable_static_export(project_dir)

            # Сборка
            logger.info(f"Building {project_id}...")
            proc = await asyncio.create_subprocess_exec(
                "bun", "run", "build",
                cwd=str(project_dir),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=300)

            if proc.returncode != 0:
                error = stderr.decode()[-500:]
                return False, f"Ошибка сборки:\n{error}"

            # Копируем в текущий деплой
            out_dir = project_dir / "out"
            current_dir = Path(PROJECTS_DIR) / "current"

            if out_dir.exists():
                if current_dir.exists():
                    shutil.rmtree(str(current_dir))
                shutil.copytree(str(out_dir), str(current_dir))

            url = f"http://{VPS_HOST}"
            return True, url

        except asyncio.TimeoutError:
            return False, "Сборка заняла слишком много времени (>5 мин)"
        except Exception as e:
            logger.error(f"Build error: {e}")
            return False, str(e)

    async def _enable_static_export(self, project_dir: Path):
        """Включает статический экспорт в next.config.js"""
        config_file = project_dir / "next.config.js"
        config_ts = project_dir / "next.config.ts"

        content = "/** @type {import('next').NextConfig} */\nconst nextConfig = { output: 'export' };\nmodule.exports = nextConfig;\n"

        target = config_ts if config_ts.exists() else config_file
        target.write_text(content)

    async def _check_port(self, port: int) -> bool:
        """Проверяет открыт ли порт"""
        try:
            proc = await asyncio.create_subprocess_exec(
                "lsof", "-i", f":{port}",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, _ = await proc.communicate()
            return bool(stdout.strip())
        except Exception:
            return False

    async def get_server_status(self, project_id: str) -> dict:
        """Статус сервера проекта"""
        is_running = project_id in _running_servers
        proc = _running_servers.get(project_id)

        if proc and proc.returncode is not None:
            # Процесс завершился
            del _running_servers[project_id]
            is_running = False

        return {
            "running": is_running,
            "port": WEB_PORT,
            "url": f"http://{VPS_HOST}:{WEB_PORT}" if is_running else None,
        }

    async def restart_server(self, project_id: str) -> tuple[bool, str]:
        """Перезапускает сервер"""
        await self.stop_server(project_id)
        await asyncio.sleep(1)
        return await self.start_dev_server(project_id)
