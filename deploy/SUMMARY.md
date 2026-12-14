# Викладка: «Підсумки дня»

Лише після «так» від Юрія. Потрібен уже викладений PR 2 (review.py).

1. Бекап: `cp -a /opt/maschtab /root/backup-summary-$(date +%Y%m%d-%H%M) && cp -a /opt/maschtab-site /root/backup-summary-site-$(date +%Y%m%d-%H%M)`
2. Двигун: `engine/store.py`, `engine/summary.py`, `engine/kristofer.py` → `/opt/maschtab/` (власник maschtab).
3. Сайт: `site/build.py` → `/opt/maschtab-site/`.
4. systemd: `cp systemd/maschtab-summary.* /etc/systemd/system/ && systemctl daemon-reload && systemctl enable --now maschtab-summary.timer && systemctl restart maschtab-kristofer`
5. Таблиця summaries створюється сама при першому записі двигуном. Пост у Telegram вимикається `MASCHTAB_SUMMARY_TG=0` у `/etc/maschtab.env`.
6. Перевірка (за бажанням, з чернеткою у бот): `sudo -u maschtab /opt/maschtab/venv/bin/python /opt/maschtab/summary.py make`.
