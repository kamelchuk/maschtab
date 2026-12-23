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
