"""База адмінки: користувачі, сесії, запрошення, чернетки, журнал дій. Окрема від news.db:
її не читає сайт, і зміна чернетки не запускає перебудову сайту.

Env: MASCHTAB_ADMIN_DB (/var/lib/maschtab-admin/admin.db). Токени сесій і запрошень зберігаються лише як sha256.
"""
import os, json, time, sqlite3, hashlib, secrets
from contextlib import contextmanager

DB = os.environ.get('MASCHTAB_ADMIN_DB', '/var/lib/maschtab-admin/admin.db')
PHOTOS = os.path.join(os.path.dirname(DB), 'photos')
SESSION_IDLE = 12 * 3600       # вихід після 12 годин без дій
SESSION_MAX = 7 * 86400        # і щонайбільше тиждень
INVITE_TTL = 72 * 3600
SCHEMA = '''
create table if not exists users(
  id integer primary key, email text not null unique, name text not null, role text not null,
  password text,                      -- хеш scrypt; NULL, доки людина не відкрила запрошення
  active integer not null default 1, created real not null, last_login real);
create table if not exists sessions(
  token text primary key, user_id integer not null references users(id) on delete cascade,
  csrf text not null, created real not null, seen real not null);
create table if not exists invites(
  token text primary key, user_id integer not null references users(id) on delete cascade, expires real not null);
create table if not exists fails(at real not null, email text not null, ip text not null);
create table if not exists drafts(
  id integer primary key, author_id integer not null references users(id), data text not null, photo text,
  status text not null,               -- draft | review | returned | publishing | published
  comment text, version integer not null default 1, nid integer, created real not null, updated real not null);
create table if not exists audit(
  id integer primary key, at real not null, user_id integer, who text not null, action text not null, target text, detail text);
'''


def init():
    os.makedirs(PHOTOS, exist_ok=True)
    with tx() as c: c.executescript(SCHEMA)
    os.chmod(DB, 0o600)


@contextmanager
def tx():
    """Одна транзакція запису: commit наприкінці, rollback при помилці."""
    c = sqlite3.connect(DB, timeout=10, isolation_level=None); c.row_factory = sqlite3.Row
    try:
        c.execute('pragma foreign_keys=on'); c.execute('begin immediate')
        yield c
        if c.in_transaction: c.execute('commit')
    except BaseException:
        if c.in_transaction: c.execute('rollback')
        raise
    finally: c.close()


def rows(q, *a):
    with tx() as c: return c.execute(q, a).fetchall()


def row(q, *a):
    r = rows(q, *a); return r[0] if r else None


def sha(t): return hashlib.sha256(t.encode()).hexdigest()


def log(c, user, action, target='', detail=''):
    c.execute('insert into audit(at, user_id, who, action, target, detail) values (?,?,?,?,?,?)',
              (time.time(), user['id'] if user else None, user['name'] if user else 'сервер', action, str(target)[:300], str(detail)[:1000]))


# ---------- запрошення (перший пароль і відновлення доступу) ----------
def invite(c, uid):
    """Нове одноразове посилання; попередні посилання цієї людини більше не діють."""
    t = secrets.token_urlsafe(32)
    c.execute('delete from invites where user_id=?', (uid,))
    c.execute('insert into invites values (?,?,?)', (sha(t), uid, time.time() + INVITE_TTL))
    return t


INVITED = 'select u.* from invites i join users u on u.id=i.user_id where i.token=? and i.expires>? and u.active=1'


def invited(token): return row(INVITED, sha(token), time.time())


def accept(token, pw_hash):
    """Встановлює пароль за запрошенням. Посилання згорає, усі старі сесії людини закриваються."""
    with tx() as c:
        u = c.execute(INVITED, (sha(token), time.time())).fetchone()
        if not u: return None
        c.execute('update users set password=? where id=?', (pw_hash, u['id']))
        c.execute('delete from invites where user_id=?', (u['id'],)); c.execute('delete from sessions where user_id=?', (u['id'],))
        c.execute('delete from fails where email=?', (u['email'],))
        log(c, u, 'встановлено пароль', u['email'])
        return u


# ---------- сесії ----------
def session_new(c, uid):
    t = secrets.token_urlsafe(32); now = time.time()
    c.execute('delete from sessions where seen<? or created<?', (now - SESSION_IDLE, now - SESSION_MAX))
    c.execute('insert into sessions values (?,?,?,?,?)', (sha(t), uid, secrets.token_urlsafe(24), now, now))
    return t


def session_user(token):
    """Користувач за cookie. Роль читається щоразу з бази, тож зміна ролі чи вимкнення діють одразу."""
    now = time.time()
    with tx() as c:
        u = c.execute('select u.*, s.csrf, s.seen from sessions s join users u on u.id=s.user_id '
                      'where s.token=? and s.seen>? and s.created>? and u.active=1', (sha(token), now - SESSION_IDLE, now - SESSION_MAX)).fetchone()
        if u and now - u['seen'] > 60: c.execute('update sessions set seen=? where token=?', (now, sha(token)))
        return u


# ---------- захист від підбору пароля ----------
def blocked(email, ip):
    """5 помилок на пару пошта+IP, 20 з одного IP або 50 на пошту з усіх адрес за 15 хвилин."""
    with tx() as c:
        c.execute('delete from fails where at<?', (time.time() - 900,))
        n = lambda w, *a: c.execute('select count(*) from fails where ' + w, a).fetchone()[0]
        return n('email=? and ip=?', email, ip) >= 5 or n('ip=?', ip) >= 20 or n('email=?', email) >= 50


def fail(email, ip):
    with tx() as c: c.execute('insert into fails values (?,?,?)', (time.time(), email, ip))


def draft(did):
    r = row('select d.*, u.name author from drafts d join users u on u.id=d.author_id where d.id=?', did)
    return dict(r, data=json.loads(r['data'])) if r else None
