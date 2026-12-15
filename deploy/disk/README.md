# Диск сервера: автоприбирання і сповіщення (15.12.2026)

- `engine/diskwatch.py` + `systemd/maschtab-diskwatch.{service,timer}`: кожні 30 хв перевіряє `/`; понад 85% (MASCHTAB_DISK_ALERT_PCT) Кристофер пише Юрію, повтор не частіше ніж раз на 6 год, і ще раз, коли диск повернувся в норму.
- `systemd/docker-weekly-prune.{service,timer}`: щонеділі 03:30 Київ видаляє кеш збірки Docker і образи, не використані жодним контейнером і старші 7 днів. Контейнери й томи (дані mediamonitor) не чіпає.
- `deploy/disk/journald-maschtab.conf`: системний журнал не більше 1 ГБ.

## Деплой (root)
```
cd /root/shena/maschtab-live && git fetch origin <гілка> && git checkout -B disk-20261215 FETCH_HEAD
install -o root -g maschtab -m 640 engine/diskwatch.py /opt/maschtab/diskwatch.py
install -m 644 systemd/maschtab-diskwatch.* systemd/docker-weekly-prune.* /etc/systemd/system/
mkdir -p /etc/systemd/journald.conf.d && install -m 644 deploy/disk/journald-maschtab.conf /etc/systemd/journald.conf.d/maschtab.conf
systemctl daemon-reload && systemctl restart systemd-journald
systemctl enable --now maschtab-diskwatch.timer docker-weekly-prune.timer
systemctl start maschtab-diskwatch.service && journalctl -u maschtab-diskwatch -n 3
```
Перевірка сповіщення: `MASCHTAB_DISK_ALERT_PCT=1` разово (див. гілку деплою).

## Відкат
`systemctl disable --now maschtab-diskwatch.timer docker-weekly-prune.timer`, видалити ці unit-файли й /etc/systemd/journald.conf.d/maschtab.conf, `systemctl daemon-reload`.
