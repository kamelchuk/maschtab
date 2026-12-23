"""Сховище новин MASCHTAB (Юрій 09.12.2026: спочатку сайт, потім Telegram, потім Слово).

Двигун (користувач maschtab) записує сюди кожну готову новину ДО публікації в Telegram;
сайт (build.py, користувач maschtabsite) читає сховище лише на читання і будує сторінку /news/<id>/.
Номери новин сховища починаються з ID_BASE, щоб не перетинатися зі старими адресами /news/<номер поста в TG>/.

Env: MASCHTAB_STORE (/var/lib/maschtab/news.db). Фото кладуться поруч у img/<id>.jpg (чисте фото без заголовка).
"""
import os, json, time, sqlite3

DB = os.environ.get('MASCHTAB_STORE', '/var/lib/maschtab/news.db')
IMG = os.path.join(os.path.dirname(DB), 'img')
ID_BASE = 100000
SCHEMA = '''create table if not exists news(
  id integer primary key,
  src_id text,            -- id поста першоджерела (канал/номер)
  ts real not null,       -- час публікації на сайті (unix)
  data text not null,     -- JSON новини: title, body, rubric, src, link, tags, long, en, photo_by, photo_link ...
  photo text,             -- шлях до чистого фото або NULL (текстова картка)
  tg_msg integer,         -- номер поста в @maschtabua після відправки
  tg_err text,
  slovo_id text,          -- id поста на платформі «Слово» (коли з'явиться API)
  slovo_err text,
  updated real)'''
SUMMARY_SCHEMA = '''create table if not exists summaries(
  day text primary key,   -- дата за Києвом, YYYY-MM-DD
  data text not null,     -- JSON: title, intro, items [{id, line}]
  status text not null,   -- draft | published | rejected
  tg_msg integer,
  created real, published real)'''


def connect(ro=False):
    if ro:
        return sqlite3.connect(f'file:{DB}?mode=ro', uri=True, timeout=10)
    os.makedirs(IMG, exist_ok=True)
    c = sqlite3.connect(DB, timeout=10, isolation_level=None)  # autocommit; транзакції явні
    c.execute(SCHEMA); c.execute(SUMMARY_SCHEMA)
    return c


def _chmod(path, mode=0o644):
    try: os.chmod(path, mode)  # сайт працює від іншого користувача і має лише читати
    except OSError: pass


def _chmod_db(): _chmod(DB, 0o664)  # група maschtab пише: адмінка працює від окремого користувача maschtabadmin


def add(item, photo=None):
    """Записує новину, повертає її номер на сайті. photo: JPEG-байти чистого фото або None."""
    keep = ('title', 'body', 'rubric', 'src', 'link', 'links', 'tags', 'when', 'long', 'en', 'photoBy', 'photoUrl', 'img_id', 'id', 'update', 'grave', 'author')
    data = {k: item[k] for k in keep if item.get(k) is not None}
    c = connect()
    try:
        c.execute('begin immediate')  # двигун і Крістофер пишуть з різних процесів: номер видаємо під блокуванням
        nid = max(ID_BASE, c.execute('select coalesce(max(id), 0) from news').fetchone()[0]) + 1
        path = None
        if photo:
            path = os.path.join(IMG, f'{nid}.jpg')
            with open(path + '.tmp', 'wb') as fh: fh.write(photo)
            os.replace(path + '.tmp', path); _chmod(path)
        now = time.time()
        c.execute('insert into news(id, src_id, ts, data, photo, updated) values (?,?,?,?,?,?)',
                  (nid, item.get('id'), now, json.dumps(data, ensure_ascii=False), path, now))
        c.execute('commit')
    except Exception:
        c.execute('rollback'); raise
    finally:
        c.close()
    _chmod_db()
    return nid


def mark(nid, **fields):
    """Оновлює статус каналу: tg_msg / tg_err / slovo_id / slovo_err."""
    allowed = {'tg_msg', 'tg_err', 'slovo_id', 'slovo_err'}
    fields = {k: v for k, v in fields.items() if k in allowed}
    if not fields: return
    c = connect()
    try: c.execute(f"update news set {', '.join(k + '=?' for k in fields)}, updated=? where id=?", (*fields.values(), time.time(), nid))
    finally: c.close()


def items(ro=True):
    """Усі новини сховища (для сайту), найновіші першими. Якщо сховища ще немає — порожній список."""
    if ro and not os.path.exists(DB): return []
    c = connect(ro)
    try: rows = c.execute('select id, src_id, ts, data, photo, tg_msg from news order by id desc').fetchall()
    finally: c.close()
    out = []
    for nid, src_id, ts, data, photo, tg_msg in rows:
        d = json.loads(data); d.update({'sid': nid, 'src_id': src_id, 'ts': ts, 'photo': photo, 'tg_msg': tg_msg})
        out.append(d)
    return out


# ---------- щоденна вибіркова перевірка і виправлення (Юрій 10.12) ----------

def get(nid):
    """Одна новина сховища як dict (data + службові поля) або None."""
    c = connect(True) if os.path.exists(DB) else None
    if not c: return None
    try: row = c.execute('select id, ts, data, tg_msg from news where id=?', (nid,)).fetchone()
    finally: c.close()
    if not row: return None
    d = json.loads(row[2]); d.update({'sid': row[0], 'ts': row[1], 'tg_msg': row[3]})
    return d


def _patch(nid, fn):
    """Змінює JSON новини під блокуванням: fn(data) змінює dict на місці."""
    c = connect()
    try:
        c.execute('begin immediate')
        row = c.execute('select data from news where id=?', (nid,)).fetchone()
        if not row: c.execute('rollback'); return False
        d = json.loads(row[0]); fn(d)
        c.execute('update news set data=?, updated=? where id=?', (json.dumps(d, ensure_ascii=False), time.time(), nid))
        c.execute('commit'); return True
    except Exception:
        c.execute('rollback'); raise
    finally:
        c.close()


def sample(n=5, hours=24):
    """n випадкових новин за останні hours годин, які ще ніхто не перевіряв."""
    if not os.path.exists(DB): return []
    c = connect(True)
    try: rows = c.execute('select id, data from news where ts > ? order by random()', (time.time() - hours * 3600,)).fetchall()
    finally: c.close()
    out = []
    for nid, data in rows:
        d = json.loads(data)
        if 'review' in d or 'hidden' in d or 'author' in d: continue  # лише AI-новини, які є на сайті
        out.append(nid)
        if len(out) >= n: break
    return out


def review(nid, status, who):
    """Позначка перевірки: status = 'sent' | 'ok' | 'fix'."""
    return _patch(nid, lambda d: d.__setitem__('review', {'status': status, 'who': who, 'at': time.time()}))


def correct(nid, fields, note, who):
    """Виправлення після перевірки: нові title/body/long/en, запис у журнал виправлень, час зміни (dateModified на сайті)."""
    now = time.time()
    def fn(d):
        for k in ('title', 'body', 'long', 'en', 'rubric'):
            if fields.get(k): d[k] = fields[k]
        if note: d.setdefault('corrections', []).append({'at': now, 'note': note, 'who': who})  # без note — технічна правка (одруківка)
        d['modified'] = now
        d['review'] = {'status': 'fixed', 'who': who, 'at': now}
    return _patch(nid, fn)


def hide(nid, hidden, who, reason=''):
    """Знімає новину з сайту (або повертає). Запис лишається у сховищі; build.py видаляє сторінки."""
    def fn(d):
        if hidden: d['hidden'] = {'at': time.time(), 'who': who, 'reason': reason}
        else: d.pop('hidden', None)
    return _patch(nid, fn)


# ---------- підсумки дня (Юрій 10.12, пункт 3 плану) ----------

def day_items(start, end):
    """Новини сховища з start по end (unix), найстаріші першими."""
    if not os.path.exists(DB): return []
    c = connect(True)
    try: rows = c.execute('select id, ts, data from news where ts >= ? and ts < ? order by ts', (start, end)).fetchall()
    finally: c.close()
    out = []
    for nid, ts, data in rows:
        d = json.loads(data)
        if d.get('hidden'): continue
        d.update({'sid': nid, 'ts': ts}); out.append(d)
    return out


def summary_save(day, data, status='draft', tg_msg=None):
    c = connect(); now = time.time()
    try:
        c.execute('insert into summaries(day, data, status, tg_msg, created, published) values (?,?,?,?,?,?) '
                  'on conflict(day) do update set data=excluded.data, status=excluded.status, tg_msg=coalesce(excluded.tg_msg, summaries.tg_msg), '
                  'published=case when excluded.status=\'published\' then ? else summaries.published end',
                  (day, json.dumps(data, ensure_ascii=False), status, tg_msg, now, now if status == 'published' else None, now))
    finally: c.close()
    _chmod_db()


def summary_get(day):
    if not os.path.exists(DB): return None
    c = connect(True)
    try: row = c.execute('select data, status, tg_msg from summaries where day=?', (day,)).fetchone()
    except sqlite3.OperationalError: return None
    finally: c.close()
    if not row: return None
    d = json.loads(row[0]); d.update({'day': day, 'status': row[1], 'tg_msg': row[2]}); return d
