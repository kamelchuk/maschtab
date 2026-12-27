# Адмінка https://maschtab.com/admin/ (або прихована адреса, див. «Прихована адреса адмінки»)

Викладати лише після «так» від Юрія. DNS не потрібен: адмінка живе на тому ж домені.

## Ролі

| | Журналіст | Адмін | Модератор | Суперадмін |
|---|---|---|---|---|
| Писати матеріали, надсилати на перевірку | так | так | так | так |
| Публікувати, повертати автору | | так | так | так |
| Виправляти і знімати новини, зокрема AI | | так | так | так |
| Призначати й вимикати адмінів і журналістів, журнал дій | | | так | так |
| Призначати модератора | | | | так |

Суперадміна створює лише команда на сервері. Права описані в `admin/roles.py`.

## Як це влаштовано
- `admin/app.py` (Flask + waitress) слухає 127.0.0.1:8095, назовні його віддає nginx.
- Користувачі, сесії, чернетки, журнал: `/var/lib/maschtab-admin/admin.db` (700/600, користувач `maschtabadmin`). Файл `/etc/maschtab.env` адмінці недоступний.
- Публікація, виправлення і зняття пишуть у `/var/lib/maschtab/news.db`; `maschtab-site-trigger.path` одразу перебудовує сайт.
- Telegram адмінка не чіпає: пости треба виправляти або видаляти вручну. Матеріали з адмінки виходять лише на сайті і лише українською.
- Новини до 09.12.2026 (номери менші за 100000) у сховищі відсутні, з адмінки їх не змінити.

## Перед встановленням
23.12.2026 на сервері ще не було змін із PR 2 і PR 4 (store.py = f9280da, build.py = 496c0d5, kristofer.py = d9a550a).
Спершу викласти їх за `deploy/REVIEW-SEO.md` і `deploy/SUMMARY.md` та перевірити сайт: новий build.py читає `site/pages/redaktsiya.html`
і `site/pages/yak-my-pratsiuiemo.html`, без них збірка впаде, а kristofer.py потребує `review.py` і `summary.py`.

## Встановлення (root на сервері, з копії репозиторію)
```bash
set -e -o pipefail
B=/root/backup-admin-$(date +%Y%m%d-%H%M%S); mkdir -p $B
cp -a /opt/maschtab/store.py /opt/maschtab-site/build.py $B/; cp -a /etc/nginx $B/nginx
sqlite3 /var/lib/maschtab/news.db ".backup $B/news.db"
# перед копіюванням: живі store.py і build.py мають збігатися з main до цієї зміни; інакше спершу перенести відмінності
git show 1fbe4e8:engine/store.py | diff - /opt/maschtab/store.py
git show 1fbe4e8:site/build.py | diff - /opt/maschtab-site/build.py   # відмінності зупиняють встановлення (set -e)

# 1. рушій і сайт
install -o maschtab -g maschtab -m 644 engine/store.py /opt/maschtab/store.py
install -o maschtabsite -g maschtabsite -m 644 site/build.py /opt/maschtab-site/build.py
# 2. користувач і права: сховище пише група maschtab
id maschtabadmin 2>/dev/null || useradd --system --no-create-home --shell /usr/sbin/nologin -g maschtab maschtabadmin
chmod 2775 /var/lib/maschtab /var/lib/maschtab/img; chmod 664 /var/lib/maschtab/news.db
install -d -o maschtabadmin -g maschtab -m 700 /var/lib/maschtab-admin
# 3. новий store.py тримає права 664; зі старим рушій повертав би 644 і адмінка не змогла б писати
systemctl restart maschtab-engine maschtab-kristofer
# 4. адмінка
install -d -m 755 /opt/maschtab-admin; cp -r admin/*.py admin/requirements.txt admin/templates admin/static /opt/maschtab-admin/
python3 -m venv /opt/maschtab-admin/venv && /opt/maschtab-admin/venv/bin/pip install -r /opt/maschtab-admin/requirements.txt
chmod -R a+rX /opt/maschtab-admin
cp systemd/maschtab-admin.service /etc/systemd/system/ && systemctl daemon-reload && systemctl enable --now maschtab-admin
# 5. nginx (спершу звірити живий файл сайту з deploy/nginx/maschtab.conf)
install -m 644 deploy/nginx/maschtab-admin-proxy.conf /etc/nginx/snippets/
bash deploy/admin-path.sh --write-only   # /etc/nginx/snippets/maschtab-admin-locations.conf; без нього nginx -t не пройде
cp deploy/nginx/maschtab.conf <файл сайту в /etc/nginx/sites-enabled/>
nginx -t && systemctl reload nginx
# 6. посилання для входу суперадміна (одноразове, 72 години); ADMIN_PATH — щоб посилання вело на актуальну адресу
AP=$(sed -n 's/^ADMIN_PATH=//p' /etc/maschtab-admin.env 2>/dev/null | tail -n 1)
runuser -u maschtabadmin -- env ADMIN_PATH="$AP" MASCHTAB_DIR=/opt/maschtab MASCHTAB_STORE=/var/lib/maschtab/news.db MASCHTAB_ADMIN_DB=/var/lib/maschtab-admin/admin.db \
  /opt/maschtab-admin/venv/bin/python /opt/maschtab-admin/app.py superadmin <пошта> "<Ім'я Прізвище>"
```
Далі суперадмін додає модератора в розділі «Команда» і передає йому посилання.

## Перевірка
- Без ADMIN_PATH: `curl -sI https://maschtab.com/admin/` веде на `/admin/vhid/`; `curl -s -o /dev/null -w '%{http_code}' https://maschtab.com/admin/static/admin.css` дає 200.
- З ADMIN_PATH — див. нижче «Прихована адреса адмінки».
- `ss -ltnp | grep 8095` показує лише 127.0.0.1.
- Після наступної новини рушія: `stat -c %a /var/lib/maschtab/news.db` дає 664, у `journalctl -u maschtab-engine` немає помилок.
- `systemctl start maschtab-site` проходить без Traceback.

## Прихована адреса адмінки (ADMIN_PATH)
Репозиторій публічний, тому адресу `/admin/` знає кожен. Щоб адмінка відкривалася лише за секретною адресою
`https://maschtab.com/<ADMIN_PATH>/`, секрет задається на сервері й ніколи не потрапляє в код чи git.

- ADMIN_PATH не задано (або немає файлу `/etc/maschtab-admin.env`): усе як раніше, адмінка на `/admin/`.
- ADMIN_PATH задано: адмінка (вхід, запрошення, статика, усі посилання й форми) працює під `/<ADMIN_PATH>/`,
  а `/admin` і `/admin/...` віддають звичайну сторінку 404 сайту. Пароль, ліміт спроб входу в nginx і в адмінці, CSRF — без змін.
- Вимоги: 16–128 символів, лише `A-Z a-z 0-9 _ -`. Непридатне значення ігнорується: адмінка лишається на `/admin/`, а скрипт нічого не змінює.

Увімкнути (root на сервері, з копії репозиторію цієї гілки; адмінка вже встановлена за кроками вище):
```bash
# 1. оновити код адмінки, службу і конфіг nginx
cp admin/*.py /opt/maschtab-admin/ && cp -r admin/templates admin/static /opt/maschtab-admin/ && chmod -R a+rX /opt/maschtab-admin
cp systemd/maschtab-admin.service /etc/systemd/system/ && systemctl daemon-reload
cp deploy/nginx/maschtab.conf <файл сайту в /etc/nginx/sites-enabled/>   # тепер підключає snippets/maschtab-admin-locations.conf
# 2. секрет: придумати самому (наприклад, openssl rand -hex 16) і записати лише сюди
install -m 600 /dev/null /etc/maschtab-admin.env
echo "ADMIN_PATH=<секрет>" > /etc/maschtab-admin.env
# 3. записати location-и nginx, перевірити nginx -t, перезапустити адмінку й nginx (за помилки nginx -t старий файл повертається)
bash deploy/admin-path.sh
```
Перевірка: `curl -s -o /dev/null -w '%{http_code}' https://maschtab.com/admin/` дає 404;
`curl -sI https://maschtab.com/<секрет>/` веде на `/<секрет>/vhid/`. Старі входи злітають (кука прив'язана до шляху) — треба увійти знову.
Запрошення, видані до зміни, вели на `/admin/zaproshennia/...` і більше не працюють: видати нові кнопкою «Нове посилання».

Змінити секрет: виправити `/etc/maschtab-admin.env` і знову `bash deploy/admin-path.sh`.
Повернути `/admin/`: прибрати рядок ADMIN_PATH (або файл) і знову `bash deploy/admin-path.sh`.
Секрет видно в журналі доступу nginx (`/var/log/nginx/access.log`, лише root/adm) і в `/etc/nginx/snippets/maschtab-admin-locations.conf`.

## Втрачено пароль
Модератор або суперадмін натискає «Нове посилання» в «Команді». Для суперадміна повторити команду з кроку 6.

## Відкат
```bash
systemctl disable --now maschtab-admin
cp -a $B/nginx/. /etc/nginx/ && nginx -t && systemctl reload nginx
cp -a $B/store.py /opt/maschtab/; cp -a $B/build.py /opt/maschtab-site/; systemctl restart maschtab-engine maschtab-kristofer
```
Новини, зняті в адмінці, після відкату build.py знову з'являться на сайті.
