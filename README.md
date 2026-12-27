# MASCHTAB — server code

Snapshot of the live server code taken on **2026-12-09**.

## Layout → where it lives on the server

| Repo folder      | Server path                      |
|------------------|----------------------------------|
| `engine/`        | `/opt/maschtab`                  |
| `site/`          | `/opt/maschtab-site`             |
| `admin/`         | `/opt/maschtab-admin` (see `deploy/ADMIN.md`) |
| `systemd/`       | `/etc/systemd/system`            |
| `deploy/nginx/`  | `/etc/nginx/sites-available`     |

`engine/requirements.txt` and `site/requirements.txt` are `pip freeze` of the
respective venvs (`/opt/maschtab/venv`, `/opt/maschtab-site/venv`).

## Secrets

All secrets (API keys, bot tokens) live **only** in `/etc/maschtab.env` on the
server. They are never committed here.

## Not tracked

Runtime state (`*.jsonl` logs, `seen_ids.json`, `polls.json`, `pending.json`,
`recent_hashes.json`, `site/data/`, `site/public/`) and venvs are git-ignored.

## Прихована адреса адмінки (ADMIN_PATH)

Репозиторій публічний, тож адреса `/admin/` відома всім. Адмінку можна перенести на секретну адресу
`https://maschtab.com/<ADMIN_PATH>/`: секрет живе лише на сервері у файлі `/etc/maschtab-admin.env`
(рядок `ADMIN_PATH=...`, 16–128 символів `A-Z a-z 0-9 _ -`) і не потрапляє ні в код, ні в git.

- Не задано — усе як раніше, адмінка на `/admin/`.
- Задано — адмінка працює лише під `/<ADMIN_PATH>/`, а `/admin/` віддає звичайну 404 сайту.

Увімкнути (root на сервері): записати `ADMIN_PATH=<секрет>` у `/etc/maschtab-admin.env` (права 600),
оновити `admin/`, `systemd/maschtab-admin.service` і `deploy/nginx/maschtab.conf` на сервері та запустити
`bash deploy/admin-path.sh` — він пише `/etc/nginx/snippets/maschtab-admin-locations.conf`, перевіряє `nginx -t`
і перезапускає адмінку та nginx. Покроково — у `deploy/ADMIN.md`, розділ «Прихована адреса адмінки».
