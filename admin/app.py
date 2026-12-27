#!/usr/bin/env python3
"""Адмінка maschtab.com: https://maschtab.com/admin/ або прихована адреса https://maschtab.com/<ADMIN_PATH>/ (nginx -> 127.0.0.1:8095).

  python3 app.py serve                                  # служба maschtab-admin
  python3 app.py superadmin ПОШТА "Ім'я Прізвище"       # створити суперадміна або дати йому нове посилання для входу

Журналіст пише чернетку -> «На перевірку» -> адмін, модератор або суперадмін публікує чи повертає з коментарем.
Публікація = запис у сховище двигуна (engine/store.py); сайт перебудовується сам. У Telegram адмінка нічого не надсилає.

Env: MASCHTAB_DIR (/opt/maschtab, звідки береться store.py), MASCHTAB_STORE, MASCHTAB_ADMIN_DB, MASCHTAB_SITE_URL, MASCHTAB_ADMIN_PORT,
     ADMIN_PATH (секретний шлях адмінки, 16–128 символів A-Z a-z 0-9 _ -; не задано — як раніше, /admin/).
     Той самий ADMIN_PATH має бути в nginx: deploy/admin-path.sh пише для нього файл з location (див. deploy/ADMIN.md).
"""
import os, re, io, sys, json, time, hmac, hashlib, sqlite3, datetime, urllib.parse
from zoneinfo import ZoneInfo
from flask import Flask, Blueprint, request, g, abort, redirect, render_template, url_for, make_response, send_file, flash
from werkzeug.security import generate_password_hash, check_password_hash
from PIL import Image, ImageOps

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]
sys.path.append(os.environ.get('MASCHTAB_DIR', '/opt/maschtab'))
import db, roles, store

SITE = os.environ.get('MASCHTAB_SITE_URL', 'https://maschtab.com').rstrip('/')
PORT = int(os.environ.get('MASCHTAB_ADMIN_PORT', '8095'))
COOKIE = '__Secure-maschtab-admin'
KYIV = ZoneInfo('Europe/Kyiv')
MIN_PW = 12
RUBRICS = ('Війна', 'Політика', 'Офіційно', 'Економіка', 'Енергетика', 'Київ', 'Суспільство', 'Життя', 'Наука і технології', 'Спорт')  # як у site/build.py
STATUS = {'draft': 'Чернетка', 'review': 'На перевірці', 'returned': 'Повернуто', 'publishing': 'Публікується', 'published': 'Опубліковано'}
PER_PAGE = 50
Image.MAX_IMAGE_PIXELS = 40_000_000
ADMIN_PATH_RE = r'[A-Za-z0-9_-]{16,128}'  # та сама перевірка в deploy/admin-path.sh


def admin_prefix(value):
    """Префікс адмінки: '/<ADMIN_PATH>' або, якщо змінну не задано чи вона непридатна, як раніше '/admin'.
    Непридатне значення не закриває вхід: deploy/admin-path.sh його теж відкидає, тож nginx лишається на /admin/."""
    v = (value or '').strip().strip('/')
    if not v: return '/admin'
    if re.fullmatch(ADMIN_PATH_RE, v): return '/' + v
    print('ADMIN_PATH не підходить (потрібно 16–128 символів A-Z a-z 0-9 _ -): адмінка лишається на /admin/', file=sys.stderr)
    return '/admin'


ADMIN = admin_prefix(os.environ.get('ADMIN_PATH'))  # секрет лише в оточенні служби, у коді й git його немає

app = Flask(__name__, static_url_path=ADMIN + '/static')
app.config.update(MAX_CONTENT_LENGTH=12 * 1024 * 1024, MAX_FORM_MEMORY_SIZE=1024 * 1024)
app.secret_key = os.urandom(32)  # лише для підпису одноразових повідомлень (flash); входи зберігаються в базі
app.config.update(SESSION_COOKIE_NAME='__Secure-maschtab-flash', SESSION_COOKIE_SECURE=True, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax', SESSION_COOKIE_PATH=ADMIN + '/')
bp = Blueprint('a', __name__, url_prefix=ADMIN)
DUMMY = generate_password_hash(os.urandom(16).hex())


# ---------- кожен запит ----------
PUBLIC = {'a.login', 'a.invite', 'static'}


def client_ip(): return request.headers.get('X-Real-IP') or request.remote_addr or '?'  # заголовок ставить nginx; служба слухає лише 127.0.0.1


@app.before_request
def guard():
    g.user = None
    if request.method not in ('GET', 'HEAD', 'POST', 'OPTIONS'): abort(405)
    if request.method == 'POST':  # запити з чужих сайтів відхиляємо ще до читання форми
        origin = request.headers.get('Origin')
        if origin != SITE and not (origin is None and request.headers.get('Sec-Fetch-Site') == 'same-origin'): abort(403)
    if request.endpoint == 'static': return
    t = request.cookies.get(COOKIE)
    if t: g.user = db.session_user(t)
    if request.endpoint in PUBLIC: return
    if request.endpoint is None: abort(404)
    if not g.user: return redirect(url_for('a.login'))
    if request.method == 'POST' and not hmac.compare_digest(request.form.get('csrf', '').encode(), g.user['csrf'].encode()): abort(403)


@app.after_request
def headers(r):
    r.headers['Content-Security-Policy'] = "default-src 'none'; style-src 'self'; img-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
    r.headers['X-Content-Type-Options'] = 'nosniff'; r.headers['X-Frame-Options'] = 'DENY'
    r.headers['Referrer-Policy'] = 'same-origin'
    r.headers['Strict-Transport-Security'] = 'max-age=31536000'
    if request.endpoint != 'static': r.headers['Cache-Control'] = 'no-store'
    return r


@app.context_processor
def ctx():
    u = g.get('user')
    return dict(me=u, R=roles, STATUS=STATUS, RUBRICS=RUBRICS, SITE=SITE, is_editor=bool(u) and roles.can_edit(u['role']))


@app.template_filter('dt')
def dt(ts): return datetime.datetime.fromtimestamp(ts, KYIV).strftime('%d.%m.%Y %H:%M') if ts else '—'


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(405)
@app.errorhandler(409)
@app.errorhandler(413)
def err(ex):
    text = {403: 'Немає доступу до цієї дії.', 404: 'Сторінку не знайдено.', 413: 'Файл завеликий: до 12 МБ.',
            409: 'Матеріал тим часом змінився. Відкрийте його ще раз.'}.get(ex.code, 'Запит не вдалося виконати.')
    return render_template('error.html', text=text), ex.code


def editor_only():
    if not roles.can_edit(g.user['role']): abort(403)


# ---------- вхід ----------
@bp.route('/vhid/', methods=['GET', 'POST'])
def login():
    if g.user: return redirect(url_for('a.home'))
    msg = ''; email = request.form.get('email', '').strip().lower()[:200]
    if request.method == 'POST':
        if db.blocked(email, client_ip()): return render_template('login.html', msg='Забагато спроб. Зачекайте 15 хвилин.', email=email), 429
        u = db.row('select * from users where email=?', email)
        ok = check_password_hash((u and u['password']) or DUMMY, request.form.get('password', '')[:500])  # однаковий час для наявних і відсутніх пошт
        if ok and u and u['password'] and u['active']:
            with db.tx() as c:
                t = db.session_new(c, u['id'])
                c.execute('update users set last_login=? where id=?', (time.time(), u['id'])); c.execute('delete from fails where email=? and ip=?', (email, client_ip()))
                db.log(c, u, 'вхід', client_ip())
            r = redirect(url_for('a.home'))
            r.set_cookie(COOKIE, t, max_age=db.SESSION_MAX, secure=True, httponly=True, samesite='Lax', path=ADMIN + '/')
            return r
        db.fail(email, client_ip()); msg = 'Пошта або пароль неправильні.'
    return render_template('login.html', msg=msg, email=email), 401 if msg else 200


@bp.post('/vyhid/')
def logout():
    with db.tx() as c: c.execute('delete from sessions where token=?', (db.sha(request.cookies.get(COOKIE, '')),))
    r = redirect(url_for('a.login')); r.delete_cookie(COOKIE, path=ADMIN + '/', secure=True, httponly=True, samesite='Lax')
    return r


@bp.route('/zaproshennia/<token>/', methods=['GET', 'POST'])
def invite(token):
    u = db.invited(token)
    if not u: return render_template('error.html', text='Посилання вже використане або застаріло. Попросіть нове у того, хто вас запросив.'), 410
    msg = ''
    if request.method == 'POST':
        p = request.form.get('password', '')
        if not MIN_PW <= len(p) <= 500: msg = f'Пароль має бути не коротший за {MIN_PW} символів.'
        elif p != request.form.get('again', ''): msg = 'Паролі не збігаються.'
        elif u['email'].split('@')[0] in p.lower() or len(set(p)) < 5: msg = 'Пароль надто простий.'
        elif db.accept(token, generate_password_hash(p)): flash('Пароль встановлено. Тепер увійдіть.'); return redirect(url_for('a.login'))
        else: abort(409)
    return render_template('invite.html', u=u, msg=msg, MIN_PW=MIN_PW), 400 if msg else 200


# ---------- матеріали ----------
def fields(old=None):
    """Поля форми матеріалу. Повертає (data, помилка)."""
    f = lambda k, n: request.form.get(k, '').replace('\r\n', '\n').strip()[:n]
    d = {'title': f('title', 200), 'rubric': f('rubric', 40), 'lede': f('lede', 600), 'text': f('text', 40000), 'points': f('points', 1000),
         'src': f('src', 120), 'link': f('link', 1000), 'photo_by': f('photo_by', 150), 'photo_link': f('photo_link', 1000)}
    for k in ('title', 'src', 'photo_by', 'lede'): d[k] = ' '.join(d[k].split())
    if not d['title']: return d, 'Додайте заголовок.'
    if d['rubric'] not in RUBRICS: return d, 'Оберіть рубрику.'
    for k in ('link', 'photo_link'):
        if d[k] and not good_url(d[k]): return d, 'Посилання має починатися з https:// або http://.'
    return d, ''


def good_url(u):
    try: x = urllib.parse.urlsplit(u)
    except ValueError: return False
    return x.scheme in ('http', 'https') and bool(x.hostname) and not re.search(r'\s', u)


def paras(t): return [' '.join(x.split()) for x in t.split('\n') if x.strip()]


def missing(d, photo):
    """Чого бракує, щоб надіслати на перевірку чи опублікувати."""
    if not d['lede']: return 'Додайте лід: 1–2 речення про головне.'
    if not paras(d['text']): return 'Додайте текст.'
    if bool(d['src']) != bool(d['link']): return 'Для джерела потрібні і назва, і посилання. Якщо матеріал власний, залиште обидва поля порожніми.'
    if photo and not d['photo_by']: return 'Вкажіть автора або джерело фото.'
    return ''


def read_photo():
    """Фото з форми -> чистий JPEG (перекодовуємо: зникають EXIF, геомітки і все, що не є картинкою)."""
    up = request.files.get('photo')
    if not up or not up.filename: return None, ''
    try:
        im = Image.open(up.stream, formats=('JPEG', 'PNG', 'WEBP')); im = ImageOps.exif_transpose(im).convert('RGB')
    except Exception: return None, 'Не вдалося прочитати фото. Підходять JPEG, PNG і WebP.'
    if min(im.size) < 300: return None, 'Фото замале: потрібно щонайменше 300 пікселів по меншій стороні.'
    im.thumbnail((2000, 2000)); b = io.BytesIO(); im.save(b, 'JPEG', quality=90); return b.getvalue(), ''


def my_draft(did, edit=False):
    """Чернетка, до якої є доступ: журналіст бачить лише свої і править їх, доки вони не на перевірці."""
    d = db.draft(did)
    if not d or not (roles.can_edit(g.user['role']) or d['author_id'] == g.user['id']): abort(404)
    if edit and not editable(d): abort(409)
    return d


def editable(d): return d['status'] in (('draft', 'returned', 'review') if roles.can_edit(g.user['role']) else ('draft', 'returned'))


def move(c, d, status, **kw):
    """Змінює статус, лише якщо з моменту відкриття сторінки матеріал не змінився."""
    ver = request.form.get('version', '')
    kw = {'status': status, 'updated': time.time(), **kw}
    n = c.execute(f"update drafts set {', '.join(k + '=?' for k in kw)}, version=version+1 where id=? and version=? and status=?",
                  (*kw.values(), d['id'], int(ver) if ver.isdigit() else -1, d['status'])).rowcount
    if n != 1: abort(409)


@bp.get('/')
def home():
    q = 'select d.id, d.status, d.updated, d.nid, d.comment, json_extract(d.data, \'$.title\') title, json_extract(d.data, \'$.rubric\') rubric, u.name author from drafts d join users u on u.id=d.author_id '
    order = ' order by d.updated desc limit 100'
    if not roles.can_edit(g.user['role']): return render_template('home.html', review=[], items=db.rows(q + 'where d.author_id=?' + order, g.user['id']))
    return render_template('home.html', review=db.rows(q + "where d.status='review' order by d.updated"), items=db.rows(q + "where d.status<>'review'" + order))


@bp.route('/material/novyi/', methods=['GET', 'POST'])
def draft_new():
    if request.method == 'GET': return render_template('draft.html', d={'data': {}, 'status': 'draft', 'version': 0}, can_edit=True, msg='')
    data, msg = fields(); photo, pmsg = read_photo(); msg = msg or pmsg
    if msg: return render_template('draft.html', d={'data': data, 'status': 'draft', 'version': 0}, can_edit=True, msg=msg), 400
    now = time.time()
    with db.tx() as c:
        did = c.execute('insert into drafts(author_id, data, status, created, updated) values (?,?,?,?,?)', (g.user['id'], json.dumps(data, ensure_ascii=False), 'draft', now, now)).lastrowid
        if photo: c.execute('update drafts set photo=? where id=?', (save_photo(did, 1, photo), did))
        db.log(c, g.user, 'створено матеріал', did, data['title'])
    flash('Чернетку збережено.'); return redirect(url_for('a.draft', did=did))


def save_photo(did, version, b):
    """Нова версія — новий файл, щоб невдале збереження не зіпсувало попереднє фото."""
    name = f'{did}-{version}-{os.urandom(4).hex()}.jpg'
    with open(os.path.join(db.PHOTOS, name), 'wb') as fh: fh.write(b)
    return name


def drop_photo(name):
    if name:
        try: os.remove(os.path.join(db.PHOTOS, name))
        except FileNotFoundError: pass


@bp.route('/material/<int:did>/', methods=['GET', 'POST'])
def draft(did):
    d = my_draft(did, edit=request.method == 'POST')
    if request.method == 'GET': return render_template('draft.html', d=d, can_edit=editable(d), msg='')
    data, msg = fields(); photo, pmsg = read_photo(); msg = msg or pmsg
    if msg: return render_template('draft.html', d={**d, 'data': data}, can_edit=True, msg=msg), 400
    drop = photo or request.form.get('photo_drop')
    name = save_photo(did, d['version'] + 1, photo) if photo else (None if drop else d['photo'])
    try:
        with db.tx() as c:
            move(c, d, d['status'], data=json.dumps(data, ensure_ascii=False), photo=name)
            db.log(c, g.user, 'змінено матеріал', did, data['title'])
    except BaseException:
        if photo: drop_photo(name)
        raise
    if drop: drop_photo(d['photo'])
    flash('Зміни збережено.'); return redirect(url_for('a.draft', did=did))


@bp.get('/material/<int:did>/foto/')
def draft_photo(did):
    d = my_draft(did)
    if not d['photo']: abort(404)
    return send_file(os.path.join(db.PHOTOS, d['photo']), mimetype='image/jpeg')


@bp.post('/material/<int:did>/<any(nadislaty, vidklykaty, povernuty, opublikuvaty, vydalyty):act>/')
def draft_act(did, act):
    d = my_draft(did); st = d['status']; mine = d['author_id'] == g.user['id']
    if act in ('povernuty', 'opublikuvaty'): editor_only()
    if act in ('nadislaty', 'opublikuvaty'):
        lack = missing(d['data'], d['photo'])
        if lack: flash(lack); return redirect(url_for('a.draft', did=did))
    if act == 'nadislaty':
        if not mine or st not in ('draft', 'returned'): abort(409)
        with db.tx() as c: move(c, d, 'review', comment=None); db.log(c, g.user, 'надіслано на перевірку', did, d['data']['title'])
        flash('Надіслано на перевірку.')
    elif act == 'vidklykaty':
        if not mine or st != 'review': abort(409)
        with db.tx() as c: move(c, d, 'draft'); db.log(c, g.user, 'відкликано з перевірки', did, d['data']['title'])
        flash('Матеріал знову в чернетках.')
    elif act == 'povernuty':
        note = request.form.get('comment', '').strip()[:2000]
        if st != 'review': abort(409)
        if not note: flash('Напишіть автору, що доопрацювати.'); return redirect(url_for('a.draft', did=did))
        with db.tx() as c: move(c, d, 'returned', comment=note); db.log(c, g.user, 'повернуто автору', did, note)
        flash('Повернуто автору з коментарем.')
    elif act == 'vydalyty':
        if not (mine or roles.can_edit(g.user['role'])) or st not in ('draft', 'returned'): abort(409)
        with db.tx() as c:
            move(c, d, st); c.execute('delete from drafts where id=?', (did,)); db.log(c, g.user, 'видалено чернетку', did, d['data']['title'])
        drop_photo(d['photo']); flash('Чернетку видалено.'); return redirect(url_for('a.home'))
    else: publish(d)
    return redirect(url_for('a.draft', did=did))


def publish(d):
    """Спершу позначаємо матеріал як «публікується», щоб подвійне натискання не створило дві новини."""
    if d['status'] not in ('draft', 'returned', 'review'): abort(409)
    with db.tx() as c: move(c, d, 'publishing')
    x = d['data']; bullets = paras(x['points'])[:3]
    item = {'title': x['title'], 'body': x['lede'], 'rubric': x['rubric'], 'src': x['src'] or 'Maschtab', 'link': x['link'], 'author': d['author'],
            'long': {'lede': x['lede'], 'bullets': bullets, 'paragraphs': paras(x['text']), 'seo': x['lede'][:160]}}
    try:
        photo = None
        if d['photo']:
            item['photoBy'] = x['photo_by']; item['photoUrl'] = x['photo_link'] or x['link'] or SITE
            with open(os.path.join(db.PHOTOS, d['photo']), 'rb') as fh: photo = fh.read()
        nid = store.add(item, photo)
    except Exception:
        app.logger.exception('publish %s', d['id'])
        with db.tx() as c: c.execute("update drafts set status=? where id=? and status='publishing'", (d['status'], d['id']))
        flash('Не вдалося опублікувати. Матеріал збережено, спробуйте ще раз.'); return
    with db.tx() as c:
        c.execute("update drafts set status='published', nid=?, comment=null where id=?", (nid, d['id'])); db.log(c, g.user, 'опубліковано', nid, x['title'])
    flash('Опубліковано. Сторінка на сайті з\'явиться за хвилину-дві.')


# ---------- новини, що вже на сайті ----------
def stored(q, page):
    if not os.path.exists(store.DB): return []
    c = store.connect(True)
    try: rs = c.execute('select id, ts, data from news order by id desc').fetchall() if q else c.execute('select id, ts, data from news order by id desc limit ? offset ?', (PER_PAGE + 1, (page - 1) * PER_PAGE)).fetchall()
    finally: c.close()
    out = [dict(json.loads(d), sid=i, ts=ts) for i, ts, d in rs]
    if q: out = [n for n in out if q.lower() in n['title'].lower() or q == str(n['sid'])][(page - 1) * PER_PAGE:page * PER_PAGE + 1]
    return out


@bp.get('/novyny/')
def news():
    editor_only(); q = request.args.get('q', '').strip()[:100]; page = max(1, min(10000, request.args.get('p', 1, int)))
    its = stored(q, page)
    return render_template('news.html', items=its[:PER_PAGE], q=q, page=page, more=len(its) > PER_PAGE)


EDITABLE = ('title', 'body', 'rubric', 'long', 'en')


def fingerprint(n): return hashlib.sha256(json.dumps([n.get(k) for k in EDITABLE], ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def get_news(nid):
    n = store.get(nid)
    if not n: abort(404)
    return n


@bp.route('/novyny/<int:nid>/', methods=['GET', 'POST'])
def news_edit(nid):
    editor_only(); n = get_news(nid)
    if request.method == 'GET': return render_template('news_edit.html', n=n, fp=fingerprint(n))
    if request.form.get('fp') != fingerprint(n): abort(409)
    f = lambda k: request.form.get(k, '').replace('\r\n', '\n').strip()[:40000]
    note = ' '.join(f('note').split())[:500]; new = {'title': ' '.join(f('title').split()), 'body': f('body'), 'rubric': f('rubric')}
    # структура long/en лишається такою, як її записав двигун: міняємо лише тексти
    if n.get('long'): new['long'] = {**n['long'], 'lede': f('long_lede'), 'bullets': paras(f('long_bullets'))[:3], 'paragraphs': paras(f('long_paragraphs'))}
    if n.get('en'): new['en'] = {**n['en'], 'headline': f('en_headline'), 'lede': f('en_lede'), 'points': paras(f('en_points'))[:3], 'paragraphs': paras(f('en_paragraphs'))}
    msg = ''
    if not new['title'] or not new['body'] or new['rubric'] not in RUBRICS: msg = 'Заголовок, короткий текст і рубрика обов\'язкові.'
    elif any(not v[k] for v in (new.get('long'), new.get('en')) if v for k in ('lede', 'paragraphs')) or (n.get('en') and not new['en']['headline']): msg = 'Лід, текст і англійський заголовок не можуть бути порожніми.'
    elif not note and not request.form.get('minor'): msg = 'Опишіть для читачів, що виправлено, або позначте, що це лише одруківка.'
    if msg: return render_template('news_edit.html', n={**n, **new}, fp=fingerprint(n), msg=msg, note=note), 400
    changed = {k: v for k, v in new.items() if v != n.get(k)}
    if not changed: flash('Змін немає.'); return redirect(url_for('a.news_edit', nid=nid))
    if not store.correct(nid, changed, note, g.user['name']): abort(404)
    with db.tx() as c: db.log(c, g.user, 'виправлено новину', nid, (note or 'одруківка') + ' | було: ' + n['title'])
    flash('Збережено. Сайт оновиться за хвилину-дві.' + (' Пост у Telegram не змінився: виправте його вручну.' if n.get('tg_msg') else ''))
    return redirect(url_for('a.news_edit', nid=nid))


@bp.post('/novyny/<int:nid>/<any(zniaty, povernuty):act>/')
def news_hide(nid, act):
    editor_only(); n = get_news(nid); why = request.form.get('reason', '').strip()[:500]; off = act == 'zniaty'
    if off and not why: flash('Вкажіть причину зняття.'); return redirect(url_for('a.news_edit', nid=nid))
    store.hide(nid, off, g.user['name'], why)
    with db.tx() as c: db.log(c, g.user, 'знято з сайту' if off else 'повернуто на сайт', nid, f"{n['title']} {why}".strip())
    flash(('Новину знято з сайту.' + (' Пост у Telegram лишився: видаліть його вручну.' if n.get('tg_msg') else '')) if off else 'Новина повернеться на сайт за хвилину-дві.')
    return redirect(url_for('a.news_edit', nid=nid))


# ---------- команда ----------
def managed(uid):
    """Людина, якою поточний користувач має право керувати. Собою і рівними керувати не можна."""
    u = db.row('select * from users where id=?', uid)
    if not u: abort(404)
    if not roles.can_manage(g.user['role'], u['role']) or u['id'] == g.user['id']: abort(403)
    return u


def team_page(link='', who='', msg='', code=200, form=None):
    us = db.rows("select * from users order by case role when 'superadmin' then 0 when 'moderator' then 1 when 'admin' then 2 else 3 end, name")
    return render_template('team.html', users=us, link=link, who=who, msg=msg, form=form or {}), code


def link_for(t): return SITE + url_for('a.invite', token=t)


def manager_only():
    if not roles.MANAGES[g.user['role']]: abort(403)


@bp.route('/komanda/', methods=['GET', 'POST'])
def team():
    manager_only()
    if request.method == 'GET': return team_page()
    email = request.form.get('email', '').strip().lower(); name = ' '.join(request.form.get('name', '').split())[:80]; role = request.form.get('role', '')
    if not roles.can_manage(g.user['role'], role): abort(403)
    if not re.fullmatch(r'[^@\s]{1,64}@[a-z0-9.-]+\.[a-z0-9-]{2,}', email) or not name: return team_page(msg='Вкажіть ім\'я та правильну пошту.', code=400, form=request.form)
    try:
        with db.tx() as c:
            uid = c.execute('insert into users(email, name, role, created) values (?,?,?,?)', (email, name, role, time.time())).lastrowid
            t = db.invite(c, uid); db.log(c, g.user, 'додано людину', email, roles.NAMES[role])
    except sqlite3.IntegrityError: return team_page(msg='Людина з такою поштою вже є в команді.', code=400, form=request.form)
    return team_page(link_for(t), name)  # посилання показуємо один раз і ніде не зберігаємо


@bp.post('/komanda/<int:uid>/<any(rol, vymknuty, uvimknuty, posylannia):act>/')
def team_act(uid, act):
    manager_only(); u = managed(uid)
    with db.tx() as c:
        if act == 'rol':
            role = request.form.get('role', '')
            if not roles.can_assign(g.user['role'], u['role'], role): abort(403)
            c.execute('update users set role=? where id=?', (role, uid)); db.log(c, g.user, 'змінено роль', u['email'], f"{roles.NAMES[u['role']]} → {roles.NAMES[role]}")
        elif act == 'posylannia':
            if not u['active']: abort(409)
            t = db.invite(c, uid); db.log(c, g.user, 'нове посилання для входу', u['email'])
        else:
            on = act == 'uvimknuty'; c.execute('update users set active=? where id=?', (int(on), uid))
            if not on: c.execute('delete from sessions where user_id=?', (uid,)); c.execute('delete from invites where user_id=?', (uid,))
            db.log(c, g.user, 'увімкнено доступ' if on else 'вимкнено доступ', u['email'])
    if act == 'posylannia': return team_page(link_for(t), u['name'])
    flash('Збережено.'); return redirect(url_for('a.team'))


@bp.get('/zhurnal/')
def journal():
    manager_only()
    return render_template('journal.html', items=db.rows('select * from audit order by id desc limit 300'))


app.register_blueprint(bp)


def superadmin(email, name):
    """Лише з сервера: в адмінці роль суперадміна видати не можна."""
    db.init(); email = email.strip().lower()
    with db.tx() as c:
        u = c.execute('select * from users where email=?', (email,)).fetchone()
        if u: uid = u['id']; c.execute("update users set role='superadmin', active=1 where id=?", (uid,))
        else: uid = c.execute('insert into users(email, name, role, created) values (?,?,?,?)', (email, name, 'superadmin', time.time())).lastrowid
        t = db.invite(c, uid); db.log(c, None, 'посилання суперадміна', email)
    return f'{SITE}{ADMIN}/zaproshennia/{t}/'


if __name__ == '__main__':
    if sys.argv[1:2] == ['serve']:
        from waitress import serve
        db.init(); serve(app, host='127.0.0.1', port=PORT, threads=8, ident=None, max_request_body_size=13 * 1024 * 1024)
    elif sys.argv[1:2] == ['superadmin'] and len(sys.argv) == 4: print(superadmin(sys.argv[2], sys.argv[3]))
    else: print(__doc__)
