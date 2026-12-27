"""Прихована адреса адмінки (ADMIN_PATH). Запуск: pytest admin/tests

Адмінка читає ADMIN_PATH під час імпорту, тому кожен варіант перевіряємо в окремому процесі."""
import os, subprocess, sys, textwrap
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SECRET = 'test-only-' + 'x' * 14  # лише для тестів; справжнє значення живе в /etc/maschtab-admin.env на сервері
SCRIPT = f'{ROOT}/deploy/admin-path.sh'

CHECK = textwrap.dedent('''
    import re, sys, json
    sys.path[:0] = [sys.argv[1] + '/admin', sys.argv[1] + '/engine']
    import app as A, store
    store.connect().close()
    P = A.ADMIN; SITE = 'https://maschtab.com'; PW = 'correct-horse-battery'
    c = A.app.test_client(); h = {'X-Real-IP': '1.2.3.4'}
    def get(p): return c.get(p, base_url=SITE, headers=h)
    def post(p, **d): return c.post(p, base_url=SITE, data=d, headers={**h, 'Origin': SITE})
    link = A.superadmin('boss@x.ua', 'Бос')
    t = re.search(r'/zaproshennia/([\\w-]+)/', link).group(1)
    out = {'prefix': P, 'link_ok': link.startswith(SITE + P + '/zaproshennia/')}
    out['invite'] = post(P + f'/zaproshennia/{t}/', password=PW, again=PW).status_code
    r = post(P + '/vhid/', email='boss@x.ua', password=PW)
    out['login'] = r.status_code; out['login_to'] = r.location; out['cookie'] = r.headers.get('Set-Cookie', '')
    home = get(P + '/'); out['home'] = home.status_code
    out['css_href'] = P + '/static/admin.css' in home.text
    out['forms_ok'] = all(a.startswith(P + '/') for a in re.findall(r'action="([^"]+)"', home.text))
    out['links_ok'] = all(a.startswith((P + '/', SITE, 'http')) for a in re.findall(r'href="([^"]+)"', home.text))
    out['css'] = get(P + '/static/admin.css').status_code
    out['team_link'] = SITE + P + '/zaproshennia/' in post(P + '/komanda/', csrf=re.search(r'name="csrf" value="([^"]+)"', home.text).group(1),
                                                              email='j@x.ua', name='J', role='journalist').text
    out['old'] = [get(p).status_code for p in ('/admin/', '/admin/vhid/', '/admin/static/admin.css')] if P != '/admin' else []
    anon = A.app.test_client().get(P + '/komanda/', base_url=SITE, headers=h)
    out['anon_to'] = anon.location
    print(json.dumps(out))
''')


def run_app(tmp_path, admin_path):
    env = {**os.environ, 'MASCHTAB_STORE': f'{tmp_path}/store/news.db', 'MASCHTAB_ADMIN_DB': f'{tmp_path}/admin/admin.db',
           'MASCHTAB_DIR': f'{ROOT}/engine', 'MASCHTAB_SITE_URL': 'https://maschtab.com'}
    env.pop('ADMIN_PATH', None)
    if admin_path is not None: env['ADMIN_PATH'] = admin_path
    r = subprocess.run([sys.executable, '-c', CHECK, ROOT], env=env, capture_output=True, text=True, cwd=str(tmp_path))
    assert r.returncode == 0, r.stdout + r.stderr
    import json
    return json.loads(r.stdout.strip().splitlines()[-1]), r.stderr


@pytest.mark.parametrize('value', [None, '', 'short', 'has space in the middle!!', '../../etc/passwd/aaaaaaaa'])
def test_without_valid_admin_path_admin_stays_where_it_was(tmp_path, value):
    out, _ = run_app(tmp_path, value)
    assert out['prefix'] == '/admin' and out['link_ok'] and out['invite'] == 302 and out['login'] == 302 and out['home'] == 200
    assert 'Path=/admin/' in out['cookie'] and out['css'] == 200 and out['css_href'] and out['anon_to'].endswith('/admin/vhid/')


def test_secret_path_moves_whole_admin(tmp_path):
    out, _ = run_app(tmp_path, SECRET)
    p = '/' + SECRET
    assert out['prefix'] == p and out['link_ok'] and out['team_link']  # посилання-запрошення ведуть на нову адресу
    assert out['invite'] == 302 and out['login'] == 302 and out['login_to'].endswith(p + '/') and out['home'] == 200
    assert f'Path={p}/' in out['cookie'] and 'Secure' in out['cookie'] and 'HttpOnly' in out['cookie']
    assert out['css'] == 200 and out['css_href'] and out['forms_ok'] and out['links_ok']
    assert out['anon_to'].endswith(p + '/vhid/')
    assert out['old'] == [404, 404, 404]  # стара адреса в самій адмінці теж закрита (nginx її туди й не пускає)


def test_surrounding_slashes_ignored(tmp_path):
    out, _ = run_app(tmp_path, f' /{SECRET}/ ')
    assert out['prefix'] == '/' + SECRET


# ---------- nginx: deploy/admin-path.sh ----------
def gen(tmp_path, env_text):
    envf = tmp_path / 'maschtab-admin.env'; out = tmp_path / 'locations.conf'
    if env_text is not None: envf.write_text(env_text)
    r = subprocess.run(['bash', SCRIPT, '--write-only'], env={**os.environ, 'ENV_FILE': str(envf), 'OUT': str(out)}, capture_output=True, text=True)
    return r, (out.read_text() if out.exists() else None)


def locations(conf): return [l for l in conf.splitlines() if l.startswith('location')]


def test_nginx_without_admin_path_is_as_before(tmp_path):
    before = [
        'location ^~ /admin/ { client_max_body_size 13m; include /etc/nginx/snippets/maschtab-admin-proxy.conf; }',
        'location = /admin/vhid/ { limit_req zone=maschtab_login burst=10 nodelay; limit_req_status 429; include /etc/nginx/snippets/maschtab-admin-proxy.conf; }',
        'location ^~ /admin/zaproshennia/ { access_log off; include /etc/nginx/snippets/maschtab-admin-proxy.conf; }  # у адресі одноразовий ключ']
    for text in (None, '', 'ADMIN_PATH=\n', '# ADMIN_PATH=' + SECRET + '\n'):
        r, conf = gen(tmp_path, text); assert r.returncode == 0, r.stderr
        assert locations(conf) == before and 'return 404' not in conf


def test_nginx_with_admin_path(tmp_path):
    for text in (f'ADMIN_PATH={SECRET}\n', f'OTHER=1\nADMIN_PATH="{SECRET}"\n', f'ADMIN_PATH=old-value-aaaaaaaaaaaa\nADMIN_PATH={SECRET}\n'):
        r, conf = gen(tmp_path, text); assert r.returncode == 0, r.stderr
        ls = locations(conf); p = '/' + SECRET
        assert ls[0].startswith(f'location ^~ {p}/ ') and ls[1].startswith(f'location = {p}/vhid/ ') and 'limit_req zone=maschtab_login' in ls[1]
        assert ls[2].startswith(f'location ^~ {p}/zaproshennia/ ') and 'access_log off' in ls[2]
        assert ls[3:] == ['location = /admin { return 404; }', 'location ^~ /admin/ { return 404; }']
        assert 'old-value' not in conf


def test_nginx_rejects_bad_value_and_keeps_file(tmp_path):
    r, conf = gen(tmp_path, f'ADMIN_PATH={SECRET}\n'); assert r.returncode == 0
    for bad in ('short', 'abc def ghij klmnop', 'aaaaaaaaaaaaaaaa; return 200', 'aaaaaaaaaaaaaaaa/../x', 'a' * 129):
        r, after = gen(tmp_path, f'ADMIN_PATH={bad}\n')
        assert r.returncode == 1 and after == conf, bad


def test_python_and_nginx_agree():
    src = open(f'{ROOT}/admin/app.py', encoding='utf-8').read()
    assert "ADMIN_PATH_RE = r'[A-Za-z0-9_-]{16,128}'" in src and '^[A-Za-z0-9_-]{16,128}$' in open(SCRIPT, encoding='utf-8').read()
