# Сповіщення Кристофера (@kristoferiusbot) Юрію, коли диск сервера заповнений понад поріг.
# Запуск: systemd maschtab-diskwatch.timer кожні 30 хв. Лише stdlib, щоб працювало навіть без venv.
import json, os, shutil, time, urllib.request

K = os.environ['KR_TOKEN']; OWNER = os.environ.get('KR_OWNER', '375005180')
LIMIT = float(os.environ.get('MASCHTAB_DISK_ALERT_PCT', '85'))
REPEAT = 6 * 3600  # поки диск понад поріг, нагадуємо не частіше ніж раз на 6 годин
STATE = os.path.join(os.environ.get('STATE_DIRECTORY', '/tmp'), 'diskwatch.json')


def send(text):
    body = json.dumps({'chat_id': OWNER, 'text': text}).encode()
    req = urllib.request.Request(f'https://api.telegram.org/bot{K}/sendMessage', data=body, headers={'Content-Type': 'application/json'})
    return json.load(urllib.request.urlopen(req, timeout=30)).get('ok')


def main():
    u = shutil.disk_usage('/')
    pct = u.used * 100 / (u.used + u.free); free = u.free / 2**30  # як у df: без зарезервованих для root 5%
    st = json.load(open(STATE)) if os.path.exists(STATE) else {}
    now = time.time()
    if pct >= LIMIT:
        if now - st.get('last', 0) >= REPEAT:
            if send(f'⚠️ Диск сервера Масштабу заповнений на {pct:.0f}% (вільно {free:.1f} ГБ). '
                    f'Коли диск заповниться, сайт і канал перестануть оновлюватися. Потрібне прибирання або додатковий диск.'):
                st = {'last': now, 'alert': True}
    elif st.get('alert'):
        if send(f'✅ Диск сервера знову в нормі: {pct:.0f}% (вільно {free:.1f} ГБ).'): st = {'last': 0, 'alert': False}
    json.dump(st, open(STATE, 'w'))
    print(f'disk {pct:.1f}% free {free:.1f}G limit {LIMIT}%')


if __name__ == '__main__':
    main()
