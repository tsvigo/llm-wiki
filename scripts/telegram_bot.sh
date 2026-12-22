#!/usr/bin/env bash
# Запуск готового Telegram-клиента с профилем OpenCode V2.
set -euo pipefail
umask 077

wiki_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
export OPENCODE_TELEGRAM_HOME="$wiki_root/telegram/state"
export OPENCODE_BIN_PATH="/home/v/.local/bin/oc2"
export XDG_CONFIG_HOME="/home/v/.config-oc2"
export XDG_DATA_HOME="/home/v/.local/share-oc2"
export XDG_STATE_HOME="/home/v/.local/state-oc2"
export XDG_CACHE_HOME="/home/v/.cache-oc2"
export OPENCODE_DB="/home/v/.local/share-oc2/opencode-v2.db"
export GH_CONFIG_DIR="/home/v/.config/gh"

python3 -B - "$OPENCODE_TELEGRAM_HOME/.env" <<'PY'
from pathlib import Path
import re, stat, sys
p = Path(sys.argv[1])
if not p.is_file() or p.is_symlink():
    raise SystemExit('Нет обычного файла telegram/state/.env. Заполни его локально.')
if stat.S_IMODE(p.stat().st_mode) & 0o077:
    raise SystemExit('У файла .env слишком широкие права. Требуются права 0600.')
values = {}
for line in p.read_text().splitlines():
    key, sep, value = line.partition('=')
    if sep and not key.lstrip().startswith('#'):
        values[key.strip()] = value.strip().strip('"\'')
if not re.fullmatch(r'\d+:[A-Za-z0-9_-]+', values.get('TELEGRAM_BOT_TOKEN', '')):
    raise SystemExit('Заполни TELEGRAM_BOT_TOKEN в локальном .env. Не присылай токен в чат.')
if not re.fullmatch(r'[1-9]\d*', values.get('TELEGRAM_ALLOWED_USER_ID', '')):
    raise SystemExit('Заполни свой числовой TELEGRAM_ALLOWED_USER_ID в локальном .env.')
PY

python3 -B "$wiki_root/scripts/ensure_local_stt.py"

# Пароль штатного сервера получаем в память, без вывода и сохранения в файле.
OPENCODE_SERVER_PASSWORD="$("$OPENCODE_BIN_PATH" service get password)"
if [[ -z "$OPENCODE_SERVER_PASSWORD" ]]; then
    echo 'OpenCode V2 не вернул пароль своего сервера.' >&2
    exit 1
fi
export OPENCODE_SERVER_PASSWORD
export OPENCODE_SERVER_USERNAME="opencode"

exec node "$wiki_root/telegram/runtime/node_modules/@grinev/opencode-telegram-bot/dist/cli.js" start "$@"
