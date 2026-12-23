#!/usr/bin/env bash
# LLM Wiki — обновление локального зеркала Notion → SQLite (Notcrawl 0.7.0).
# Задание №11.1–11.2 (23.12.2026). Расписание: 01:45 Europe/Moscow (systemd).
#
# Порядок (требования §6): сохранение прежней версии → проверка места →
# снимок предыдущей версии → временная рабочая версия → синхронизация →
# проверки (integrity, schema_version, FTS, полнота, исчезновения) →
# принятие атомарным переключением ACTIVE → снимок на внешний диск →
# проверка снимка. При любой ошибке новая версия НЕ принимается.
#
# Общая блокировка: тот же файл .config/llm-wiki/backup.lock, что и у
# резервирования (F29), ограниченное ожидание flock.
set -euo pipefail
umask 0077

# Явный PATH: работа не зависит от терминала OpenCode и от PATH,
# доставшегося systemd-менеджеру (проверка §2 задания №11.3–11.5).
PATH="/home/v/.local/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export PATH

PROJ="/home/v/Documents/ChatGPT/LLM Wiki"
NOTCRAWL="$PROJ/.tools/notcrawl/notcrawl"
CONFIG="$PROJ/.config/notcrawl/config-work.toml"
TOKEN_ENV="/home/v/.config/llm-wiki/notcrawl.env"
LOCK="$PROJ/.config/llm-wiki/backup.lock"
RUN_LOG="$PROJ/.config/llm-wiki/mirror-run.log"

DATA="$PROJ/.data/notcrawl"
VERSIONS="$DATA/versions"
SNAPSHOTS="$DATA/snapshots"
ACTIVE="$DATA/ACTIVE"

MNT="${LLM_WIKI_MOUNT:-/media/v/2TB-VNESHNIY}"
EXPECT_UUID="${LLM_WIKI_UUID:-20ef338f-1bbc-49c5-9e2d-1fc5b5a13e01}"
SNAP_DEST="$MNT/Backups/LLM-Wiki-Notion/snapshots"

MIN_FREE_HOME="${LLM_WIKI_MIN_FREE_HOME:-$((10 * 1024 * 1024 * 1024))}" # внутренний диск (предположение)
P_DB="${LLM_WIKI_P_DB:-$((1 * 1024 * 1024 * 1024))}"                    # доп. расход версии (предположение 1 ГиБ)
MIN_FREE_EXT=$((50 * 1024 * 1024 * 1024))                                 # F84: минимум 50 ГиБ
P_SNAP="${LLM_WIKI_P_SNAP:-$((1 * 1024 * 1024 * 1024))}"                 # доп. расход снимка (предположение)
LOCK_WAIT="${LLM_WIKI_LOCK_WAIT:-600}"
MOUNT_WAIT="${LLM_WIKI_MOUNT_WAIT:-15}"  # ожидание automount, с (> x-systemd.device-timeout=10s)

export NOTCRAWL_NO_UPDATE_CHECK=1

log() { logger -t llm-wiki-mirror -- "$*"; printf 'llm-wiki-mirror: %s\n' "$*"; }
HANDLED=0
die() {
  HANDLED=1
  log "ERROR $1: $2"
  if [ -n "${TS_NEW:-}" ] && [ -d "${VERSIONS:-/nonexistent}/$TS_NEW" ]; then
    printf 'status=failed\ncode=%s\nreason=%s\n' "$1" "$2" \
      >"$VERSIONS/$TS_NEW/VERSION.info" 2>/dev/null || true
    chmod 600 "$VERSIONS/$TS_NEW/VERSION.info" 2>/dev/null || true
  fi
  exit 1
}
# F98 (№11.6.3): findmnt -T выводит все слои точки монтирования
# (autofs systemd-1 + ext4), поэтому отдельный столбец — несколько строк.
# Возвращаем поле только при ровно одном слое ext4; выбор первой или
# последней строки не применяется.
disk_ext4_field() {
  local col="$1" out n
  out="$(findmnt -n -o "$col" -t ext4 -T "$MNT" 2>/dev/null || true)"
  n="$(printf '%s\n' "$out" | awk 'NF { n++ } END { print n + 0 }')"
  [ "$n" -eq 1 ] || return 1
  printf '%s\n' "$out"
}
dbq() { sqlite3 "file:$1?mode=ro" "$2"; }

# Аварийное завершение (сбой под set -e) — фиксируем в журнале один раз;
# новая версия при этом остаётся непринятой (ACTIVE не переключался).
trap 'rc=$?; if [ "$rc" -ne 0 ] && [ "$HANDLED" -eq 0 ]; then log "ERROR E-ABORT: незапланированное завершение (exit $rc)"; fi' EXIT

TS_START=$SECONDS
log "=== запуск обновления зеркала ==="

# 1. Токен: только из файла, без исполнения и без вывода.
if [ -z "${NOTION_TOKEN:-}" ]; then
  [ -r "$TOKEN_ENV" ] || die E-AUTH "нет читаемого файла токена"
  _line="$(<"$TOKEN_ENV")"
  case "$_line" in
  NOTION_TOKEN=ntn_*) NOTION_TOKEN="${_line#NOTION_TOKEN=}" ;;
  *) die E-AUTH "неправильный формат файла токена" ;;
  esac
  export NOTION_TOKEN
fi

# 2. Общая блокировка (тот же файл, что у резервирования).
[ -e "$LOCK" ] || : >"$LOCK"
[ -f "$LOCK" ] && [ ! -L "$LOCK" ] || die E-LOCK "файл блокировки отсутствует или является ссылкой"
[ "$(stat -c %U "$LOCK")" = "v" ] || die E-LOCK "владелец файла блокировки не v"
exec 9>"$LOCK" || die E-LOCK "не удалось открыть файл блокировки"
flock -w "$LOCK_WAIT" 9 || die E-LOCK "блокировка удерживается дольше ${LOCK_WAIT} с"
log "общая блокировка получена (ожидание $((SECONDS - TS_START)) с)"

# 3. Прежняя активная версия обязана существовать и быть исправной.
[ -f "$ACTIVE" ] || die E-PREV "нет файла ACTIVE — активная версия не определена"
PREV="$(cat "$ACTIVE")"
[ -f "$PREV" ] || die E-PREV "активная версия отсутствует: $PREV"
[ "$(dbq "$PREV" 'PRAGMA integrity_check;')" = "ok" ] || die E-DB "прежняя версия повреждена: $PREV"
PREV_P="$(dbq "$PREV" 'SELECT count(*) FROM pages;')"
PREV_B="$(dbq "$PREV" 'SELECT count(*) FROM blocks;')"
log "прежняя версия: $PREV (pages=$PREV_P blocks=$PREV_B)"

# 4. Достаточность места на внутреннем диске до начала записи.
AVAIL_HOME="$(df -B1 --output=avail /home | tail -1 | tr -d ' ')"
NEED_HOME=$((MIN_FREE_HOME + P_DB))
[ "$AVAIL_HOME" -ge "$NEED_HOME" ] || die E-SPACE "на /home свободно ${AVAIL_HOME} Б, требуется >= ${NEED_HOME} Б"

# 5. Сеть и авторизация Notion (без вывода токена).
CODE="$(curl -sS -o /dev/null -w '%{http_code}' --max-time 10 \
  https://api.notion.com/v1/users/me || printf 000)"
[ "$CODE" != "000" ] || die E-NET "нет доступа к api.notion.com"
CODE="$(printf 'header = "Authorization: Bearer %s"\nheader = "Notion-Version: 2026-03-11"\n' \
  "$NOTION_TOKEN" |
  curl -sS -K - -o /dev/null -w '%{http_code}' --max-time 15 \
    https://api.notion.com/v1/users/me || printf 000)"
[ "$CODE" = "200" ] || die E-AUTH "авторизация Notion не прошла (http $CODE)"
log "сеть и авторизация: http 200"

# 6. Согласованный снимок предыдущей версии (VACUUM INTO, не cp).
TS_PRE="$(date +%Y%m%d-%H%M%S)"
PRE_SNP="$SNAPSHOTS/pre-update-$TS_PRE.sqlite"
[ ! -e "$PRE_SNP" ] || die E-DB "снимок уже существует: $PRE_SNP"
mkdir -p "$SNAPSHOTS"
sqlite3 "$PREV" "VACUUM INTO '$PRE_SNP';" || die E-DB "VACUUM INTO предыдущей версии не удался"
chmod 600 "$PRE_SNP"
[ "$(dbq "$PRE_SNP" 'PRAGMA integrity_check;')" = "ok" ] || die E-DB "снимок предыдущей версии повреждён"
[ "$(dbq "$PRE_SNP" 'SELECT count(*) FROM pages;')" = "$PREV_P" ] ||
  die E-DB "снимок предыдущей версии не совпадает по числу страниц"
log "снимок предыдущей версии: $PRE_SNP"

# 7. Новая временная рабочая версия (отдельный датированный каталог).
TS_NEW="$(date +%Y%m%d-%H%M%S)"
while [ -e "$VERSIONS/$TS_NEW" ]; do
  sleep 1
  TS_NEW="$(date +%Y%m%d-%H%M%S)"
done
mkdir -p "$VERSIONS/$TS_NEW"
chmod 700 "$VERSIONS/$TS_NEW"
NEWDB="$VERSIONS/$TS_NEW/notcrawl.db"
printf 'status=in_progress\nts=%s\nprev=%s\n' "$TS_NEW" "$PREV" \
  >"$VERSIONS/$TS_NEW/VERSION.info"
chmod 600 "$VERSIONS/$TS_NEW/VERSION.info"

# 8. Синхронизация только в новую версию.
log "синхронизация в $NEWDB"
set +e
"$NOTCRAWL" --config "$CONFIG" --db "$NEWDB" sync --source api >>"$RUN_LOG" 2>&1
RC=$?
set -e
chmod 600 "$RUN_LOG" 2>/dev/null || true
[ "$RC" -eq 0 ] || die E-SYNC "синхронизация не удалась (exit $RC), лог: $RUN_LOG"

# 9. Проверки новой версии до принятия.
[ -f "$NEWDB" ] || die E-SYNC "база новой версии не создана"
[ "$(dbq "$NEWDB" 'PRAGMA integrity_check;')" = "ok" ] || die E-DB "integrity_check новой версии не ok"
SCHEMA="$(dbq "$NEWDB" "SELECT value FROM meta WHERE key='schema_version';")"
[ "$SCHEMA" = "4" ] || die E-DB "meta.schema_version = $SCHEMA (ожидалось 4)"
NEW_P="$(dbq "$NEWDB" 'SELECT count(*) FROM pages;')"
NEW_B="$(dbq "$NEWDB" 'SELECT count(*) FROM blocks;')"
[ "$NEW_P" -gt 0 ] || die E-DATA "новая версия пуста: pages=0"

# 9а. Необъяснимые исчезновения объектов — новая версия не принимается.
GONE_P="$(comm -23 \
  <(dbq "$PREV" 'SELECT id FROM pages ORDER BY id;') \
  <(dbq "$NEWDB" 'SELECT id FROM pages ORDER BY id;') | grep -c . || true)"
GONE_B="$(comm -23 \
  <(dbq "$PREV" 'SELECT id FROM blocks ORDER BY id;') \
  <(dbq "$NEWDB" 'SELECT id FROM blocks ORDER BY id;') | grep -c . || true)"
[ "$GONE_P" -eq 0 ] || die E-DATA "исчезло страниц: $GONE_P (pages $PREV_P -> $NEW_P)"
[ "$GONE_B" -eq 0 ] || die E-DATA "исчезло блоков: $GONE_B (blocks $PREV_B -> $NEW_B)"

# 9б. Соответствие содержимого: сверка заголовков и текстов (в hex — без
#     вывода содержимого в журнал).
DIFF_TITLES="$(diff <(dbq "$PREV" 'SELECT id || char(9) || hex(title) FROM pages ORDER BY id;') \
  <(dbq "$NEWDB" 'SELECT id || char(9) || hex(title) FROM pages ORDER BY id;') |
  grep -c '^<' || true)"
DIFF_TEXTS="$(diff <(dbq "$PREV" "SELECT id || char(9) || hex(COALESCE(text, '')) FROM blocks ORDER BY id;") \
  <(dbq "$NEWDB" "SELECT id || char(9) || hex(COALESCE(text, '')) FROM blocks ORDER BY id;") |
  grep -c '^<' || true)"

# 9в. Полнотекстовый поиск на фактическом материале: подбираем первое
#     кириллическое слово из заголовков, при неудаче — из текстов блоков
#     (заголовок может быть латинским, например «LLM Wiki»).
WORD=""
while IFS= read -r TITLE; do
  W="$(printf '%s' "$TITLE" | grep -oE '[А-Яа-яЁё]{4,}' | head -1 || true)"
  if [ -n "$W" ]; then
    WORD="$W"
    break
  fi
done < <(dbq "$NEWDB" "SELECT title FROM pages WHERE title <> '' ORDER BY id LIMIT 20;")
if [ -z "$WORD" ]; then
  while IFS= read -r TXT; do
    W="$(printf '%s' "$TXT" | grep -oE '[А-Яа-яЁё]{4,}' | head -1 || true)"
    if [ -n "$W" ]; then
      WORD="$W"
      break
    fi
  done < <(dbq "$NEWDB" "SELECT COALESCE(text, '') FROM blocks WHERE COALESCE(text, '') <> '' ORDER BY id LIMIT 20;")
fi
[ -n "$WORD" ] || die E-DB "не удалось подобрать слово для проверки FTS"
HITS="$(dbq "$NEWDB" "SELECT count(*) FROM page_fts WHERE page_fts MATCH '$WORD';")"
[ "$HITS" -gt 0 ] || die E-DB "page_fts не находит проверочное слово"
CFTS="$(dbq "$NEWDB" 'SELECT count(*) FROM comment_fts;')"
log "проверки: integrity ok, schema=4, FTS hits=$HITS, comments_fts=$CFTS, изменений заголовков=$DIFF_TITLES, текстов=$DIFF_TEXTS"

# 10. Принятие: атомарное переключение ACTIVE + отметка версии.
printf '%s\n' "$NEWDB" >"$ACTIVE.new"
chmod 600 "$ACTIVE.new"
mv -f "$ACTIVE.new" "$ACTIVE"
printf 'status=accepted\nts=%s\nprev=%s\npages=%s\nblocks=%s\n' \
  "$TS_NEW" "$PREV" "$NEW_P" "$NEW_B" >"$VERSIONS/$TS_NEW/VERSION.info"
chmod 600 "$VERSIONS/$TS_NEW/VERSION.info"

# 11. Проверка результата переключения.
CUR="$(cat "$ACTIVE")"
[ "$CUR" = "$NEWDB" ] || die E-SWITCH "ACTIVE указывает на $CUR вместо $NEWDB"
[ "$(dbq "$CUR" 'PRAGMA integrity_check;')" = "ok" ] || die E-SWITCH "активная версия после переключения повреждена"
log "переключение выполнено: ACTIVE -> $CUR"

# 12. Снимок новой версии на внешний диск (с проверками диска и места).
# F94 (№11.6.2): [ -d ] не инициирует automount (stat-семейство ведёт
# себя как с AT_NO_AUTOMOUNT) — открываем каталог для гарантированного
# срабатывания; файлы не создаются, содержимое не печатается.
[ -d "$MNT" ] || die E-DISK "внешний диск не смонтирован: $MNT"
if ! timeout "$MOUNT_WAIT" ls "$MNT" >/dev/null 2>&1; then
  die E-DISK "automount не инициирован или диск недоступен: $MNT"
fi
# F98 (№11.6.3): разбираем все слои точки MNT явно; допустимы только
# autofs (не более одного) и ровно один ext4. Посторонний слой или
# несколько слоёв ext4 — неоднозначность, запись прекращается.
FSTYPES="$(findmnt -n -o FSTYPE -T "$MNT" 2>/dev/null || true)"
EXT4_LAYERS=0
AUTOF_LAYERS=0
while IFS= read -r T; do
  [ -n "$T" ] || continue
  case "$T" in
  ext4) EXT4_LAYERS=$((EXT4_LAYERS + 1)) ;;
  autofs) AUTOF_LAYERS=$((AUTOF_LAYERS + 1)) ;;
  *) die E-DISK "неожиданная ФС '$T' в точке $MNT" ;;
  esac
done <<<"$FSTYPES"
[ "$EXT4_LAYERS" -eq 1 ] || die E-DISK "ожидался ровно один слой ext4 в $MNT, найдено: $EXT4_LAYERS"
[ "$AUTOF_LAYERS" -le 1 ] || die E-DISK "неоднозначные слои autofs ($AUTOF_LAYERS) в $MNT"
# Фактически доступная ФС (statfs): магия ext2/3/4 — ef53.
FS_MAGIC="$(stat -f -c %t -- "$MNT" 2>/dev/null || true)"
[ "$FS_MAGIC" = "ef53" ] || die E-DISK "фактически доступная ФС не ext4 (magic '$FS_MAGIC'): $MNT"
FSTYPE="$(disk_ext4_field FSTYPE || true)"
[ "$FSTYPE" = "ext4" ] || die E-DISK "не удалось однозначно определить ext4 в $MNT"
ACT_UUID="$(disk_ext4_field UUID || true)"
[ -n "$ACT_UUID" ] || die E-DISK "findmnt не вернул однозначный UUID для $MNT"
[ "$ACT_UUID" = "$EXPECT_UUID" ] || die E-UUID "UUID внешнего диска не совпадает"
MP="$(disk_ext4_field TARGET || true)"
MNT_REAL="$(readlink -f -- "$MNT" 2>/dev/null || true)"
[ -n "$MP" ] && [ -n "$MNT_REAL" ] && [ "$MP" = "$MNT_REAL" ] ||
  die E-DISK "неоднозначная или неверная точка монтирования: '$MP' (путь: '$MNT_REAL')"
case "$MP" in
/media/v/2TB-VNESHNIY | /run/media/v/2TB-VNESHNIY) ;;
*) die E-DISK "неожиданная точка монтирования: $MP" ;;
esac
mkdir -p "$SNAP_DEST"
[ -w "$SNAP_DEST" ] || die E-DISK "нет права записи: $SNAP_DEST"
AVAIL_EXT="$(df -B1 --output=avail "$MNT" | tail -1 | tr -d ' ')"
NEED_EXT=$((MIN_FREE_EXT + P_SNAP))
[ "$AVAIL_EXT" -ge "$NEED_EXT" ] || die E-SPACE "на внешнем диске ${AVAIL_EXT} Б, требуется >= ${NEED_EXT} Б (50 ГиБ + P)"

SNAP_NEW="$SNAP_DEST/notcrawl-$TS_NEW.sqlite"
[ ! -e "$SNAP_NEW" ] || die E-DISK "снимок уже существует: $SNAP_NEW"
sqlite3 "$NEWDB" "VACUUM INTO '$SNAP_NEW';" || die E-DISK "VACUUM INTO на внешний диск не удался"
chmod 600 "$SNAP_NEW"

# 13. Самостоятельная проверка снимка.
[ "$(dbq "$SNAP_NEW" 'PRAGMA integrity_check;')" = "ok" ] || die E-DISK "снимок повреждён"
[ "$(dbq "$SNAP_NEW" 'SELECT count(*) FROM pages;')" = "$NEW_P" ] || die E-DISK "снимок: число страниц не совпадает"
[ "$(dbq "$SNAP_NEW" 'SELECT count(*) FROM blocks;')" = "$NEW_B" ] || die E-DISK "снимок: число блоков не совпадает"
SHITS="$(dbq "$SNAP_NEW" "SELECT count(*) FROM page_fts WHERE page_fts MATCH '$WORD';")"
[ "$SHITS" -gt 0 ] || die E-DISK "снимок: FTS не работает"
HASH="$(sha256sum "$SNAP_NEW" | awk '{print $1}')"
printf '%s  %s\n' "$HASH" "$(basename "$SNAP_NEW")" >"$SNAP_NEW.sha256"
chmod 600 "$SNAP_NEW.sha256"
(cd "$SNAP_DEST" && sha256sum -c --quiet "$(basename "$SNAP_NEW").sha256") ||
  die E-DISK "контрольная сумма снимка не подтверждена"
ACT_UUID2="$(disk_ext4_field UUID || true)"
[ "$ACT_UUID2" = "$EXPECT_UUID" ] || die E-UUID "UUID изменился или не определён однозначно после записи снимка"

SNAP_SIZE="$(stat -c %s "$SNAP_NEW")"
log "ИТОГ: принята версия $TS_NEW (pages=$NEW_P blocks=$NEW_B); прежняя сохранена: $PREV; снимок: $SNAP_NEW (${SNAP_SIZE} Б, sha256 ${HASH:0:12}…); длительность $((SECONDS - TS_START)) с"
exit 0