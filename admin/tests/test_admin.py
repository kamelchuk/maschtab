"""Права, вхід і публікація. Запуск: pip install -r admin/requirements.txt pytest && pytest admin/tests"""
import io, json, os, re, subprocess, sys, tempfile, time
import pytest
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TMP = tempfile.mkdtemp()
os.environ.update(MASCHTAB_STORE=f'{TMP}/store/news.db', MASCHTAB_ADMIN_DB=f'{TMP}/admin/admin.db', MASCHTAB_DIR=f'{ROOT}/engine', MASCHTAB_SITE_URL='https://maschtab.com')
sys.path[:0] = [f'{ROOT}/admin', f'{ROOT}/engine']
import app as A, db, roles, store

SITE = 'https://maschtab.com'; PW = 'correct-horse-battery'
ART = {'title': 'Заголовок <b>', 'rubric': 'Київ', 'lede': 'Лід новини.', 'text': 'Перший абзац.\nДругий </script> абзац.', 'points': '', 'src': '', 'link': '', 'photo_by': '', 'photo_link': ''}


class Client:
    def __init__(self, ip='1.1.1.1'): self.c = A.app.test_client(); self.ip = ip; self.csrf = ''
    def get(self, p): return self.c.get('/admin' + p, base_url=SITE, headers={'X-Real-IP': self.ip})
    def post(self, p, origin=SITE, **d):
        return self.c.post('/admin' + p, base_url=SITE, data={'csrf': self.csrf, **d}, headers={'X-Real-IP': self.ip, 'Origin': origin}, content_type='multipart/form-data')
    def login(self, email, pw=PW):
        r = self.post('/vhid/', email=email, password=pw)
        m = re.search(r'name="csrf" value="([^"]+)"', self.get('/').text); self.csrf = m.group(1) if m else ''
        return r


def token(html): return re.search(r'/admin/zaproshennia/([\w-]+)/', html).group(1)


def join(html, email):
    c = Client(); assert c.post(f'/zaproshennia/{token(html)}/', password=PW, again=PW).status_code == 302
    assert c.login(email).status_code == 302; return c


@pytest.fixture
def team():
    for d in ('store', 'admin'): subprocess.run(['rm', '-rf', f'{TMP}/{d}'], check=True)
    store.connect().close()
    t = {'superadmin': join(A.superadmin('boss@x.ua', 'Бос'), 'boss@x.ua')}
    t['moderator'] = join(t['superadmin'].post('/komanda/', email='mod@x.ua', name='Мод', role='moderator').text, 'mod@x.ua')
    for r in ('admin', 'journalist'): t[r] = join(t['moderator'].post('/komanda/', email=f'{r}@x.ua', name=r.title(), role=r).text, f'{r}@x.ua')
    return t


def uid(email): return db.row('select id from users where email=?', email)['id']
def role(email): return db.row('select role from users where email=?', email)['role']
def new(c, **kw):
    r = c.post('/material/novyi/', **{**ART, **kw}); assert r.status_code == 302, r.text
    return int(r.location.rstrip('/').split('/')[-1])
def act(c, did, a, **kw): return c.post(f'/material/{did}/{a}/', version=db.draft(did)['version'], **kw)
def news(**kw): return store.add({'title': 'AI новина', 'body': 'Текст.', 'rubric': 'Київ', 'src': 'Джерело', 'link': 'https://e.ua/1', 'id': 'ch/1', 'long': {'lede': 'Л', 'bullets': ['а'], 'paragraphs': ['п'], 'seo': 's'},
                                    'en': {'headline': 'H', 'lede': 'L', 'points': ['p'], 'paragraphs': ['x'], 'seo': 's'}, **kw})


def test_anonymous_sees_only_login(team):
    c = Client()
    for p in ('/', '/novyny/', '/komanda/', '/zhurnal/', '/material/novyi/'): assert c.get(p).status_code == 302 and c.get(p).location.endswith('/vhid/')
    assert c.post('/komanda/', email='h@x.ua', name='H', role='admin').status_code == 302
    assert not db.row('select 1 from users where email=?', 'h@x.ua')


def test_who_opens_what(team):
    want = {'superadmin': (200, 200, 200), 'moderator': (200, 200, 200), 'admin': (200, 403, 403), 'journalist': (403, 403, 403)}
    for r, codes in want.items(): assert tuple(team[r].get(p).status_code for p in ('/novyny/', '/komanda/', '/zhurnal/')) == codes, r


def test_who_can_grant_roles(team):
    for actor, c in team.items():
        for target in [*roles.NAMES, 'root', '']:
            code = c.post('/komanda/', email=f'{actor}-{target or "none"}@x.ua', name='N', role=target).status_code
            assert code == (200 if target in roles.MANAGES[actor] else 403), (actor, target)


def test_no_control_over_equals_superiors_or_self(team):
    m, s = team['moderator'], team['superadmin']
    for target in ('boss@x.ua', 'mod@x.ua'):
        for a in ('rol', 'vymknuty', 'posylannia'): assert m.post(f'/komanda/{uid(target)}/{a}/', role='journalist').status_code == 403
    assert m.post(f'/komanda/{uid("admin@x.ua")}/rol/', role='moderator').status_code == 403
    assert s.post(f'/komanda/{uid("boss@x.ua")}/vymknuty/').status_code == 403
    assert s.post(f'/komanda/{uid("admin@x.ua")}/rol/', role='superadmin').status_code == 403
    assert [role(f'{x}@x.ua') for x in ('boss', 'mod', 'admin')] == ['superadmin', 'moderator', 'admin']


def test_role_change_and_disable_apply_at_once(team):
    a = team['admin']; i = uid('admin@x.ua')
    team['moderator'].post(f'/komanda/{i}/rol/', role='journalist'); assert a.get('/novyny/').status_code == 403
    team['moderator'].post(f'/komanda/{i}/vymknuty/'); assert a.get('/').status_code == 302
    assert a.login('admin@x.ua').status_code == 401


def test_csrf_and_foreign_origin(team):
    c = team['superadmin']; d = dict(email='z@x.ua', name='Z', role='admin')
    assert c.post('/komanda/', origin='https://evil.example', **d).status_code == 403
    good, c.csrf = c.csrf, 'wrong'; assert c.post('/komanda/', **d).status_code == 403
    c.csrf = good; assert c.post('/komanda/', **d).status_code == 200


def test_login_throttle_and_invite_once(team):
    c = Client('9.9.9.9')
    for _ in range(5): assert c.post('/vhid/', email='mod@x.ua', password='bad').status_code == 401
    assert c.post('/vhid/', email='mod@x.ua', password=PW).status_code == 429
    assert Client('8.8.8.8').login('mod@x.ua').status_code == 302
    t = token(team['superadmin'].post(f'/komanda/{uid("mod@x.ua")}/posylannia/').text)
    assert Client().post(f'/zaproshennia/{t}/', password='short', again='short').status_code == 400
    assert Client().post(f'/zaproshennia/{t}/', password=PW + '2', again=PW + '2').status_code == 302
    assert Client().post(f'/zaproshennia/{t}/', password=PW, again=PW).status_code == 410
    assert team['moderator'].get('/').status_code == 302  # новий пароль закриває старі сесії


def test_invite_expires(team):
    t = token(team['superadmin'].post(f'/komanda/{uid("mod@x.ua")}/posylannia/').text)
    with db.tx() as c: c.execute('update invites set expires=?', (time.time() - 1,))
    assert Client().get(f'/zaproshennia/{t}/').status_code == 410


def test_session_cookie_flags_and_headers(team):
    r = Client('7.7.7.7').post('/vhid/', email='mod@x.ua', password=PW); ck = r.headers['Set-Cookie']
    assert all(x in ck for x in ('Secure', 'HttpOnly', 'SameSite=Lax', 'Path=/admin/'))
    assert "default-src 'none'" in r.headers['Content-Security-Policy'] and r.headers['Cache-Control'] == 'no-store'


def test_journalist_flow(team):
    j, a = team['journalist'], team['admin']; did = new(j)
    assert act(j, did, 'opublikuvaty').status_code == 403 and act(j, did, 'povernuty', comment='x').status_code == 403
    assert act(j, did, 'nadislaty').status_code == 302 and db.draft(did)['status'] == 'review'
    assert j.post(f'/material/{did}/', version=2, **ART).status_code == 409  # на перевірці журналіст уже не править
    act(a, did, 'povernuty', comment='Додайте цифри'); assert 'Додайте цифри' in j.get(f'/material/{did}/').text
    act(j, did, 'nadislaty'); old = db.draft(did)['version']
    assert act(a, did, 'opublikuvaty').status_code == 302
    d = db.draft(did); n = store.get(d['nid'])
    assert d['status'] == 'published' and n['author'] == 'Journalist' and n['long']['paragraphs'] == ['Перший абзац.', 'Другий </script> абзац.']
    assert a.post(f'/material/{did}/opublikuvaty/', version=old).status_code == 409 and len(store.items()) == 1


def test_journalist_cannot_see_others(team):
    did = new(team['admin']); j = team['journalist']
    for p in (f'/material/{did}/', f'/material/{did}/foto/'): assert j.get(p).status_code == 404
    assert act(j, did, 'vydalyty').status_code == 404 and db.draft(did)


def test_editor_publishes_only_what_they_saw(team):
    j, a = team['journalist'], team['admin']; did = new(j); act(j, did, 'nadislaty'); seen = db.draft(did)['version']
    act(j, did, 'vidklykaty'); act(j, did, 'nadislaty')
    assert a.post(f'/material/{did}/opublikuvaty/', version=seen).status_code == 409 and not store.items()


def test_bad_input(team):
    j = team['journalist']
    assert j.post('/material/novyi/', **{**ART, 'link': 'javascript:alert(1)'}).status_code == 400
    assert j.post('/material/novyi/', **{**ART, 'rubric': 'Нема'}).status_code == 400
    assert j.post('/material/novyi/', **ART, photo=(io.BytesIO(b'<svg onload=x>'), 'a.jpg')).status_code == 400
    assert '<b>Заголовок &lt;b&gt;</b>' in (new(j), j.get('/').text)[1]


def test_photo_is_reencoded_and_needs_credit(team):
    a = team['admin']; b = io.BytesIO(); im = Image.new('RGB', (900, 600), 'red'); ex = im.getexif(); ex[270] = 'SECRET'; im.save(b, 'JPEG', exif=ex); b.seek(0)
    did = new(a, photo=(b, 'x.jpg')); act(a, did, 'opublikuvaty'); assert db.draft(did)['status'] == 'draft'
    assert a.post(f'/material/{did}/', version=1, **{**ART, 'photo_by': 'Фотограф'}).status_code == 302
    act(a, did, 'opublikuvaty'); nid = db.draft(did)['nid']; raw = open(f'{TMP}/store/img/{nid}.jpg', 'rb').read()
    assert raw[:2] == b'\xff\xd8' and b'SECRET' not in raw


def form(n, **kw):
    return {'fp': A.fingerprint(n), 'title': n['title'], 'body': n['body'], 'rubric': n['rubric'], 'long_lede': 'Л', 'long_bullets': 'а', 'long_paragraphs': 'п', 'en_headline': 'H', 'en_lede': 'L', 'en_points': 'p', 'en_paragraphs': 'x', **kw}


def test_correct_and_hide_news(team):
    a, j = team['admin'], team['journalist']; nid = news(); n = store.get(nid); p = f'/novyny/{nid}/'
    assert j.post(p, **form(n, title='Злам', note='x')).status_code == 403 and j.post(p + 'zniaty/', reason='x').status_code == 403
    assert a.post(p, **form(n, title='Нове')).status_code == 400  # без пояснення для читачів
    assert a.post(p, **form(n, title='Нове', note='Виправлено назву')).status_code == 302
    m = store.get(nid); assert m['title'] == 'Нове' and m['corrections'][0]['note'] == 'Виправлено назву' and m['long']['seo'] == 's'
    assert a.post(p, **form(n, title='Старе', note='x')).status_code == 409  # хтось уже змінив
    a.post(p + 'zniaty/', reason='Помилка'); assert store.get(nid)['hidden']['reason'] == 'Помилка' and not store.sample() and not store.day_items(0, time.time() + 1)
    a.post(p + 'povernuty/'); assert 'hidden' not in store.get(nid)


BUILD = '''import sys, os; sys.path.insert(0, sys.argv[1]); import build
build.DATA, build.OUT = sys.argv[2] + '/data', sys.argv[2] + '/public'; build.get = None
build.main()'''


def test_site_shows_author_and_removes_hidden(team, tmp_path):
    a = team['admin']; did = new(a); act(a, did, 'opublikuvaty'); mine = db.draft(did)['nid']; ai = news(); store.mark(ai, tg_msg=77)
    old = news(title='Стара')
    con = store.connect(); con.execute('update news set ts=ts-86400*30 where id=?', (old,)); con.execute('update news set ts=ts-600 where id=?', (ai,)); con.close()
    (tmp_path / 'data').mkdir()
    # копія посту AI-новини в Telegram: після зняття новини вона не має повернутися на сайт
    (tmp_path / 'data' / 'posts.json').write_text(json.dumps({'77': {'id': 77, 'title': 'AI новина', 'body': 'Т', 'src': 'Д', 'link': 'https://e.ua', 'ts': time.time() - 500, 'tags': [], 'photo_by': '', 'photo_link': ''}}))
    def build():
        r = subprocess.run([sys.executable, '-c', BUILD, f'{ROOT}/site', str(tmp_path)], env={**os.environ, 'MASCHTAB_OFFLINE': '1', 'MASCHTAB_DIR': str(tmp_path)}, capture_output=True, text=True)
        assert r.returncode == 0 and 'ok:' in r.stdout, r.stdout + r.stderr
    page = lambda i, en='': tmp_path / 'public' / en / 'news' / str(i) / 'index.html'
    build(); h = page(mine).read_text()
    assert 'Автор: Admin' in h and '"@type": "Person", "name": "Admin"' in h and 'Другий </script>' not in h and 'рерайт, не копія' not in h
    assert h.count('<div') == h.count('</div>') and 'рерайт, не копія' in page(ai).read_text() and page(ai, 'en').exists()
    store.hide(ai, True, 'x', 'y'); store.correct(old, {'title': 'Стара виправлена'}, 'н', 'x'); build()
    assert not page(ai).exists() and not page(ai, 'en').exists() and not page(77).exists() and 'AI новина' not in (tmp_path / 'public' / 'index.html').read_text()
    assert 'Стара виправлена' in page(old).read_text()  # новини, старші за 14 днів, теж оновлюються
    store.hide(ai, False, 'x'); build(); assert page(ai).exists()
