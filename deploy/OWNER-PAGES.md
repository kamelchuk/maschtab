# Викладка: сторінки про власника, новий підвал, згода на cookies

Робити лише після «так» від Юрія. Двигун і nginx не змінюються, перезапуск служб не потрібен.

1. Бекап: `cp -a /opt/maschtab-site/{build.py,site.css,site.js,pages} /root/backup-owner-$(date +%Y%m%d-%H%M)/` (теку спершу створити).
2. `systemctl stop maschtab-site.timer maschtab-site-trigger.path`, дочекатися завершення `maschtab-site.service`.
3. Звірити, що `build.py`, `site.css`, `site.js` і `pages/` на сервері збігаються з main до цього PR. Якщо ні — зупинитися.
4. Скопіювати `site/build.py`, `site/site.css`, `site/site.js`, `site/pages/*.html` у `/opt/maschtab-site/` (власник як у наявних файлів).
5. `systemctl start maschtab-site.service` (TPL a4: один раз перебудуються всі сторінки), потім знову ввімкнути timer і path.
6. Журнали nginx мають зберігатися не довше 90 днів (так написано в політиці конфіденційності): `cat /etc/logrotate.d/nginx`.
7. Перевірити: усі адреси з `DOCS` у build.py дають 200; у підвалі є ТОВ «Масштаб Україна»; до «Погоджуюсь» немає запитів до googletagmanager.com.

Якщо викладка в інший день, оновити `DOCS_DATE` у build.py. Сховати admin@: `MASCHTAB_ADMIN_MAIL=` в `/etc/maschtab.env`.
Відкат: повернути файли з бекапу і запустити `maschtab-site.service`.
