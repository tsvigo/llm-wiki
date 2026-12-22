"""Запустить локальный STT, если он выбран в настройках Telegram."""

from pathlib import Path
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "telegram/state"
BASE_URL = "http://127.0.0.1:18747/v1"
values = {}
for line in (STATE / ".env").read_text().splitlines():
    key, sep, value = line.partition("=")
    if sep and key.strip() in ("STT_API_URL", "STT_MODEL"):
        values[key.strip()] = value.strip().strip("\"'")
if values.get("STT_API_URL") != BASE_URL:
    sys.exit(0)


def ready():
    try:
        with urllib.request.urlopen("http://127.0.0.1:18747/health", timeout=2) as response:
            result = json.load(response)
        if result.get("model") != "openai/whisper-base":
            raise RuntimeError("На выбранном порту работает другой сервис")
        return result.get("ready") is True
    except (urllib.error.URLError, TimeoutError):
        return False


if ready():
    print("Локальное распознавание уже готово.")
    sys.exit(0)

pid_path = STATE / "local-stt.pid"
if pid_path.exists():
    try:
        pid = int(pid_path.read_text())
        os.kill(pid, 0)
        raise SystemExit("Процесс STT существует, но не готов. Проверь локальный журнал перед повторным запуском.")
    except (ValueError, ProcessLookupError):
        pass

python = Path("/home/v/voicebox/backend/venv/bin/python")
if not python.is_file():
    raise SystemExit("Нет готового окружения Voicebox; зависимости автоматически не устанавливаются.")
with (STATE / "local-stt.log").open("ab") as log:
    child = subprocess.Popen(
        [str(python), "-B", str(ROOT / "scripts/local_stt.py")],
        cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
        start_new_session=True,
    )
pid_path.write_text(str(child.pid))
deadline = time.monotonic() + 45
while time.monotonic() < deadline:
    if child.poll() is not None:
        raise SystemExit("Локальный STT завершился при запуске. Проверь telegram/state/local-stt.log.")
    if ready():
        print("Локальный Whisper готов: 127.0.0.1:18747, CPU, модель из кэша.")
        sys.exit(0)
    time.sleep(0.5)
raise SystemExit("Локальный STT пока не готов. Процесс оставлен для диагностики; подробности в local-stt.log.")
