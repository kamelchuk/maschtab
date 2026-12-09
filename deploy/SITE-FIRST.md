# Перехід на «спочатку сайт» (Юрій 09.12.2026)

Новий порядок: джерела → двигун → **сховище новин** (`/var/lib/maschtab/news.db`) → сайт → Telegram (з посиланням на сайт) → Слово.
Поки `MASCHTAB_SITE_FIRST` не дорівнює `1`, двигун працює по-старому. Сайт читає сховище, лише якщо задано `MASCHTAB_STORE`.

## Встановлення (від root на сервері, з копії репозиторію)

```bash
# 1. код
cp engine/store.py engine/post.py /opt/maschtab/ && chown maschtab: /opt/maschtab/store.py /opt/maschtab/post.py
cp site/build.py /opt/maschtab-site/ && chown maschtabsite: /opt/maschtab-site/build.py
# 2. сховище: пише двигун, сайт лише читає
install -d -o maschtab -g maschtab -m 755 /var/lib/maschtab
# 3. збірка сайту одразу після нової новини
cp systemd/maschtab-site-trigger.path /etc/systemd/system/ && systemctl daemon-reload && systemctl enable --now maschtab-site-trigger.path
# 4. увімкнути
cat >> /etc/maschtab.env <<'E'
MASCHTAB_STORE=/var/lib/maschtab/news.db
MASCHTAB_SITE_FIRST=1
E
systemctl restart maschtab-engine maschtab-kristofer
```

## Перевірка
- `journalctl -u maschtab-engine -f` — після кожної новини рядок `site 100001 ready`, потім `True <заголовок>`.
- `sqlite3 /var/lib/maschtab/news.db 'select id, tg_msg, tg_err from news order by id desc limit 5'`.
- Пост у @maschtabua має рядок «Читати на Maschtab.com →».

## Відкат
Прибрати `MASCHTAB_SITE_FIRST=1` з `/etc/maschtab.env` і `systemctl restart maschtab-engine maschtab-kristofer`.
Новини, що вже вийшли через сховище, лишаються на сайті (адреси `/news/1000xx/`).
