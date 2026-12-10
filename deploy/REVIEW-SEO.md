# Викладка: вибіркова перевірка новин, сторінки редакції, розмітка Google, EN із затримкою, GA4

Робити лише після «так» від Юрія. Усе зворотне: відкат = попередні файли з бекапу.

1. Бекап: `cp -a /opt/maschtab /root/backup-review-$(date +%Y%m%d-%H%M) && cp -a /opt/maschtab-site /root/backup-review-site-$(date +%Y%m%d-%H%M)`
2. Двигун: скопіювати `engine/store.py`, `engine/review.py`, `engine/kristofer.py` у `/opt/maschtab/` (власник maschtab).
3. Сайт: скопіювати `site/build.py`, `site/pages/redaktsiya.html`, `site/pages/yak-my-pratsiuiemo.html` у `/opt/maschtab-site/`.
4. `/etc/maschtab.env`: за потреби `KR_REVIEWERS=<chat id Юрія>,<chat id Юлії>` (Юлія спершу пише боту /start; chat id видно в getUpdates). Без змінної вибірка йде лише власнику.
5. systemd: `cp systemd/maschtab-review.* /etc/systemd/system/ && systemctl daemon-reload && systemctl enable --now maschtab-review.timer && systemctl restart maschtab-kristofer`
6. Перевірка: `sudo -u maschtab /opt/maschtab/venv/bin/python /opt/maschtab/review.py sample` → у боті 5 карток із кнопками.
7. Сайт перебудує всі сторінки один раз сам (TPL a2). Перевірити https://maschtab.com/redaktsiya/, джерело сторінки новини (NewsArticle з dateModified, editor), `/sitemaps/google-news-en.xml`.

Перед викладкою заповнити в `site/pages/redaktsiya.html` рядки «ЗАПОВНИТИ» (біо і фото редакторки, власник, email). Поки вони порожні, ці рядки просто не виводяться.
