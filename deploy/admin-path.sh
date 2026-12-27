#!/usr/bin/env bash
# Адреса адмінки maschtab.com у nginx. Запуск від root на сервері, з копії репозиторію:
#
#   bash deploy/admin-path.sh               # записати location-и, перевірити nginx, перезапустити адмінку і nginx
#   bash deploy/admin-path.sh --write-only  # лише записати файл (для перевірки; nginx і служби не чіпає)
#
# Звідки береться шлях: рядок ADMIN_PATH=... у /etc/maschtab-admin.env (той самий файл читає служба
# maschtab-admin через EnvironmentFile). Секрет у git не потрапляє: і env-файл, і згенерований файл лежать лише на сервері.
#   - ADMIN_PATH не задано або файлу немає: адмінка на /admin/, як раніше.
#   - ADMIN_PATH задано: адмінка на /<ADMIN_PATH>/, а /admin і /admin/... віддають звичайну сторінку 404 сайту.
# Вимоги до ADMIN_PATH: 16–128 символів A-Z a-z 0-9 _ - (та сама перевірка в admin/app.py).
# Непридатне значення скрипт відкидає і нічого не змінює.
#
# Змінні для перевірки: ENV_FILE (типово /etc/maschtab-admin.env), OUT (типово /etc/nginx/snippets/maschtab-admin-locations.conf).
set -euo pipefail

ENV_FILE=${ENV_FILE:-/etc/maschtab-admin.env}
OUT=${OUT:-/etc/nginx/snippets/maschtab-admin-locations.conf}
PROXY=/etc/nginx/snippets/maschtab-admin-proxy.conf
WRITE_ONLY=0
case "${1:-}" in
  '') ;;
  --write-only) WRITE_ONLY=1 ;;
  *) echo "невідомий параметр: $1" >&2; exit 2 ;;
esac

AP=''
if [[ -f "$ENV_FILE" ]]; then
  # останній рядок ADMIN_PATH=...; файл не виконуємо (source), лише читаємо
  AP=$(sed -n 's/^[[:space:]]*ADMIN_PATH=//p' "$ENV_FILE" | tail -n 1)
fi
# як systemd у EnvironmentFile: пробіли з країв і одна пара лапок навколо значення не рахуються
AP="${AP#"${AP%%[![:space:]]*}"}"; AP="${AP%"${AP##*[![:space:]]}"}"
if [[ "$AP" =~ ^\"(.*)\"$ || "$AP" =~ ^\'(.*)\'$ ]]; then AP=${BASH_REMATCH[1]}; fi
AP=${AP#/}; AP=${AP%/}

if [[ -z "$AP" ]]; then
  P=/admin; HIDDEN=0
elif [[ "$AP" =~ ^[A-Za-z0-9_-]{16,128}$ ]]; then
  P="/$AP"; HIDDEN=1
else
  echo "ADMIN_PATH у $ENV_FILE не підходить: потрібно 16–128 символів A-Z a-z 0-9 _ -. Нічого не змінено." >&2
  exit 1
fi

TMP=$(mktemp "${OUT}.XXXXXX")
trap 'rm -f "$TMP"' EXIT
{
  echo "# Згенеровано deploy/admin-path.sh $(date -u +%Y-%m-%dT%H:%MZ). Не редагувати вручну і не додавати в git."
  echo "# Адмінка: заголовки безпеки ставить сама (суворіший CSP), тому snippet безпеки сайту тут не підключаємо."
  echo "location ^~ $P/ { client_max_body_size 13m; include $PROXY; }"
  echo "location = $P/vhid/ { limit_req zone=maschtab_login burst=10 nodelay; limit_req_status 429; include $PROXY; }"
  echo "location ^~ $P/zaproshennia/ { access_log off; include $PROXY; }  # у адресі одноразовий ключ"
  if [[ $HIDDEN == 1 ]]; then
    echo "# стара адреса: звичайна сторінка «не знайдено» сайту (error_page 404 /404.html у server)"
    echo "location = /admin { return 404; }"
    echo "location ^~ /admin/ { return 404; }"
  fi
} > "$TMP"
chmod 644 "$TMP"

if [[ $WRITE_ONLY == 1 ]]; then
  mv "$TMP" "$OUT"; trap - EXIT
  echo "записано $OUT ($([[ $HIDDEN == 1 ]] && echo 'прихована адреса' || echo '/admin/'))"
  exit 0
fi

# перевіряємо nginx з новим файлом; якщо не проходить — повертаємо попередній
BAK=''
if [[ -f "$OUT" ]]; then BAK=$(mktemp "${OUT}.bak.XXXXXX"); cp -p "$OUT" "$BAK"; fi
mv "$TMP" "$OUT"; trap - EXIT
if ! nginx -t; then
  if [[ -n "$BAK" ]]; then mv "$BAK" "$OUT"; else rm -f "$OUT"; fi
  echo "nginx -t не пройшов: попередній файл повернуто, нічого не перезапущено." >&2
  exit 1
fi
[[ -n "$BAK" ]] && rm -f "$BAK"

# адмінка читає ADMIN_PATH лише під час запуску
systemctl restart maschtab-admin
systemctl reload nginx
if [[ $HIDDEN == 1 ]]; then
  echo "Готово: адмінка за прихованою адресою https://maschtab.com/<ADMIN_PATH>/vhid/ (значення — у $ENV_FILE), /admin/ віддає 404."
else
  echo "Готово: адмінка на https://maschtab.com/admin/ (ADMIN_PATH не задано)."
fi
