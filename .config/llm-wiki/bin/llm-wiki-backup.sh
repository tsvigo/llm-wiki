#!/usr/bin/env bash
# LLM Wiki — ежедневное резервирование Notion средствами pagesafe 0.1.1.
# Задание №11.1–11.2 (23.12.2026). Расписание: 01:30 Europe/Moscow (systemd).
#
# Общая блокировка (замечание F29): файл .config/llm-wiki/backup.lock —
# одинаковый для всех запусков резервирования и синхронизации, на
# внутреннем диске, ограниченное ожидание, при неуспехе — уведомление.
#
# Правила: без --keep и без удаления; без записи на системный диск;
# без вывода секретов; журнал — только агрегаты и коды ошибок.
set -euo pipefail
umask 0077

# Явный PATH: работа не зависит от терминала OpenCode и от PATH,
# доставшегося systemd-менеджеру (проверка §2 задания №11.3–11.5).
PATH="/home/v/.local/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export PATH

PROJ="/home/v/Documents/ChatGPT/LLM Wiki"
NODE_BIN="/home/v/.local/bin/node"
PAGESAFE="$PROJ/.tools/pagesafe/bin/pagesafe.js"
ENV_FILE="/home/v/.config/llm-wiki/pagesafe.env"
LOCK="$PROJ/.config/llm-wiki/backup.lock"
RUN_LOG="$PROJ/.config/llm-wiki/pagesafe-run.log"

MNT="${LLM_WIKI_MOUNT:-/media/v/2TB-VNESHNIY}"
EXPECT_UUID="${LLM_WIKI_UUID:-20ef338f-1bbc-49c5-9e2d-1fc5b5a13e01}"
DEST="$MNT/Backups/LLM-Wiki-Notion/daily"

MIN_FREE=$((50 * 1024 * 1024 * 1024))                 # F84: минимум 50 ГиБ
P_MAX="${LLM_WIKI_P_MAX:-$((2 * 1024 * 1024 * 1024))}" # макс. доп. расход P (предположение 2 ГиБ)
LOCK_WAIT="${LLM_WIKI_LOCK_WAIT:-600}"                 # ограниченное ожидание, с
MOUNT_WAIT="${LLM_WIKI_MOUNT_WAIT:-15}"                # ожидание automount, с (> x-systemd.device-timeout=10s)
HOME_ID="43d758d9fc1481c58ec9f7e48a44329f"

log() { logger -t llm-wiki-backup -- "$*"; printf 'llm-wiki-backup: %s\n' "$*"; }
HANDLED=0
die() {
  HANDLED=1
  log "ERROR $1: $2"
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
# Аварийное завершение (сбой под set -e) — фиксируем в журнале один раз.
trap 'rc=$?; if [ "$rc" -ne 0 ] && [ "$HANDLED" -eq 0 ]; then log "ERROR E-ABORT: незапланированное завершение (exit $rc)"; fi' EXIT

TS_START=$SECONDS
log "=== запуск резервирования ==="

# 1. Общая блокировка: файл существует, обычный, принадлежит v; ожидание ограничено.
[ -e "$LOCK" ] || : >"$LOCK"
[ -f "$LOCK" ] && [ ! -L "$LOCK" ] || die E-LOCK "файл блокировки отсутствует или является ссылкой"
[ "$(stat -c %U "$LOCK")" = "v" ] || die E-LOCK "владелец файла блокировки не v"
exec 9>"$LOCK" || die E-LOCK "не удалось открыть файл блокировки"
flock -w "$LOCK_WAIT" 9 || die E-LOCK "блокировка удерживается дольше ${LOCK_WAIT} с"
log "общая блокировка получена (ожидание $((SECONDS - TS_START)) с)"

# 2. Внешний диск: монтирование, UUID, точка монтирования.
# F94 (№11.6.2): stat(2)/lstat(2)/fstatat(2) ведут себя как с
# AT_NO_AUTOMOUNT (man statx), поэтому [ -d ] НЕ инициирует automount.
# Надёжный признак — открытие каталога: opendir/open запускают
# automount терминального компонента (см. open(2), раздел O_PATH).
# Файлы на диске не создаются, содержимое не печатается.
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
[ "$ACT_UUID" = "$EXPECT_UUID" ] || die E-UUID "UUID не совпадает (ожидается $EXPECT_UUID)"
MP="$(disk_ext4_field TARGET || true)"
MNT_REAL="$(readlink -f -- "$MNT" 2>/dev/null || true)"
[ -n "$MP" ] && [ -n "$MNT_REAL" ] && [ "$MP" = "$MNT_REAL" ] ||
  die E-DISK "неоднозначная или неверная точка монтирования: '$MP' (путь: '$MNT_REAL')"
case "$MP" in
/media/v/2TB-VNESHNIY | /run/media/v/2TB-VNESHNIY) ;;
*) die E-DISK "неожиданная точка монтирования: $MP" ;;
esac

# 3. Запись и место: F >= 50 ГиБ + P (ровно 50 ГиБ при P>0 недостаточно).
mkdir -p "$DEST"
[ -w "$DEST" ] || die E-DISK "нет права записи: $DEST"
AVAIL="$(df -B1 --output=avail "$MNT" | tail -1 | tr -d ' ')"
NEED=$((MIN_FREE + P_MAX))
[ "$AVAIL" -ge "$NEED" ] || die E-SPACE "свободно ${AVAIL} Б, требуется не менее ${NEED} Б (50 ГиБ + P=${P_MAX})"
log "диск $MP: UUID ок, свободно ${AVAIL} Б (порог ${NEED} Б)"

# 4. Файл окружения pagesafe (только чтение, без вывода значения) и node.
[ -x "$NODE_BIN" ] || die E-NOTION "не найден node: $NODE_BIN"
[ -r "$ENV_FILE" ] || die E-AUTH "нет читаемого файла окружения pagesafe"
[ "$(stat -c %a "$ENV_FILE")" = "600" ] || die E-AUTH "права файла окружения не 600"

# 5. Снимок состава до запуска — чтобы отличить новую копию от прежних.
mapfile -t BEFORE < <(ls -1 "$DEST" 2>/dev/null | sort || true)

# 6. Запуск pagesafe. Вывод — в защищённый лог-файл проекта (в журнале
#    только агрегаты: строки pagesafe могут содержать заголовки Wiki).
log "запуск pagesafe backup --out $DEST"
set +e
(
  cd "$PROJ" &&
    "$NODE_BIN" --env-file="$ENV_FILE" "$PAGESAFE" backup --out "$DEST" --quiet
) >"$RUN_LOG" 2>&1
RC=$?
set -e
chmod 600 "$RUN_LOG" 2>/dev/null || true

case "$RC" in
0) log "pagesafe: exit 0" ;;
2) die E-PARTIAL "pagesafe завершился с ошибками предметов (exit 2), лог: $RUN_LOG" ;;
*) die E-NOTION "pagesafe не смог выполниться (exit $RC), лог: $RUN_LOG" ;;
esac

# 7. Ровно один новый датированный каталог, без перезаписи прежних.
mapfile -t AFTER < <(ls -1 "$DEST" 2>/dev/null | sort || true)
NEW_ENTRIES="$(comm -13 <(printf '%s\n' "${BEFORE[@]:-}") <(printf '%s\n' "${AFTER[@]:-}") | sed '/^$/d')"
NEW_COUNT="$(printf '%s\n' "$NEW_ENTRIES" | sed '/^$/d' | wc -l)"
[ "$NEW_COUNT" -eq 1 ] || die E-PARTIAL "ожидался один новый каталог, найдено: ${NEW_COUNT}"
NEW="$NEW_ENTRIES"
NEWDIR="$DEST/$NEW"
log "новая копия: $NEWDIR"

# 8. Проверка полноты: manifest, errors, skipped, состав, главная страница.
MF="$NEWDIR/manifest.json"
[ -f "$MF" ] || die E-PARTIAL "нет manifest.json — каталог не считается копией"
jq -e '.complete == true' "$MF" >/dev/null || die E-PARTIAL "manifest.complete != true"
ERRS="$(jq '.errors | length' "$MF")"
SKIPS="$(jq '.skipped | length' "$MF")"
[ "$ERRS" -eq 0 ] || die E-PARTIAL "manifest.errors = $ERRS"
[ "$SKIPS" -eq 0 ] || die E-PARTIAL "manifest.skipped = $SKIPS"
PAGES="$(jq '.pages' "$MF")"
MDC="$(find "$NEWDIR" -type f -name '*.md' | wc -l)"
[ "$PAGES" -gt 0 ] || die E-PARTIAL "manifest.pages = 0"
[ "$MDC" -eq "$PAGES" ] || die E-PARTIAL "md-файлов $MDC не равно manifest.pages $PAGES"
jq -e --arg id "$HOME_ID" \
  '[.objects[] | select((.id // "") | gsub("-"; "") == $id)] | length == 1' \
  "$NEWDIR/.pagesafe/index.json" >/dev/null ||
  die E-PARTIAL "главная страница Wiki отсутствует в .pagesafe/index.json"

# 9. Контрольные суммы: запись SHA256SUMS и немедленная сверка.
(
  cd "$NEWDIR" &&
    find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum >SHA256SUMS &&
    sha256sum -c --quiet SHA256SUMS
) || die E-PARTIAL "контрольные суммы не сошлись"
chmod 600 "$NEWDIR/SHA256SUMS"

# 10. Повторная проверка диска после записи.
ACT_UUID2="$(disk_ext4_field UUID || true)"
[ "$ACT_UUID2" = "$EXPECT_UUID" ] || die E-UUID "UUID изменился или не определён однозначно после записи"
AVAIL2="$(df -B1 --output=avail "$MNT" | tail -1 | tr -d ' ')"
BYTES="$(jq '.bytes' "$MF")"

log "ИТОГ: копия $NEW принята; pages=$PAGES bytes=$BYTES errors=$ERRS skipped=$SKIPS; свободно после записи ${AVAIL2} Б; длительность $((SECONDS - TS_START)) с"
exit 0