#!/usr/bin/env python3
"""Maschtab.com v1: статичний сайт, що наповнюється автоматично з Telegram-каналу @maschtabua.

Запуск:  python3 build.py            # оновити дані з каналу і перебудувати сайт
         python3 build.py --pages 40  # перший запуск: забрати глибшу історію
Результат: папка public/ (віддається nginx як є).
Джерела даних: публічна сторінка t.me/s/maschtabua + post_log.jsonl (рубрики), якщо поруч є конвеєр.
"""
import os, re, sys, json, html, time, io, datetime, urllib.request, urllib.error, shutil, hashlib
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, 'data'); OUT = os.path.join(ROOT, 'public')
CHANNEL = os.environ.get('MASCHTAB_CHANNEL', 'maschtabua')
PIPE = os.environ.get('MASCHTAB_DIR', os.path.join(os.path.dirname(ROOT), 'maschtab-telegram-test'))
SITE = os.environ.get('MASCHTAB_SITE_URL', 'https://maschtab.com').rstrip('/')
KYIV = ZoneInfo('Europe/Kyiv')
UA = 'Mozilla/5.0 (compatible; MaschtabSiteBuilder/1.0; +https://maschtab.com/pro-nas/)'

RUBRICS = [  # (назва, slug, автор-ініціали, автор)
    ('Війна', 'viyna', 'ТГ', 'Тарас Грань'), ('Політика', 'polityka', 'ІВ', 'Ірина Вежа'),
    ('Офіційно', 'ofitsiyno', 'ВП', 'Віра Протокол'), ('Економіка', 'ekonomika', 'БК', 'Богдан Курсенко'),
    ('Енергетика', 'enerhetyka', 'БК', 'Богдан Курсенко'), ('Київ', 'kyiv', 'ОК', 'Остап Карпенко'),
    ('Суспільство', 'suspilstvo', 'НГ', 'Наталка Громада'), ('Життя', 'zhyttia', 'ЛС', 'Леся Світанок'),
    ('Наука і технології', 'tekhnolohii', 'МЦ', 'Максим Цифра'), ('Спорт', 'sport', 'АС', 'Андрій Старт'),
]
SHOW_AUTHORS = os.environ.get('MASCHTAB_SHOW_AUTHORS', '0') == '1'  # імена AI-авторів ще не затверджені
RUB = {r[0]: r for r in RUBRICS}
MONTHS = ['січня', 'лютого', 'березня', 'квітня', 'травня', 'червня', 'липня', 'серпня', 'вересня', 'жовтня', 'листопада', 'грудня']
DAYS = ['Понеділок', 'Вівторок', 'Середа', 'Четвер', "П'ятниця", 'Субота', 'Неділя']
MONTHS_NOM = ['Січень', 'Лютий', 'Березень', 'Квітень', 'Травень', 'Червень', 'Липень', 'Серпень', 'Вересень', 'Жовтень', 'Листопад', 'Грудень']
e = html.escape


def eu(u):
    """Посилання з тексту джерела: лише http(s), інакше «#» (без javascript: тощо)."""
    return e(u) if re.match(r'https?://', u or '', re.I) else '#'


def ldj(obj):
    """JSON-LD у <script>: екрануємо <, >, & щоб заголовок не міг закрити тег."""
    return json.dumps(obj, ensure_ascii=False).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')


OFFLINE = os.environ.get('MASCHTAB_OFFLINE') == '1'  # лише перебудова з наявних даних, без мережі (для перевірок)
FULL = '--full' in sys.argv  # перебудувати всі сторінки, навіть незмінні
TPL = 'a4'  # версія шаблонів: змініть, щоб перебудувати всі сторінки новин після зміни дизайну
PER_PAGE = 100  # новин на сторінці «Ще новини» (стрічка, рубрики)
MAX_PAGES = 20  # скільки сторінок пагінації; далі — архів за датами
FROZEN_DAYS = 14  # новини старші за це не перевіряються щоразу: їхні сторінки вже зібрані
GA_ID = os.environ.get('MASCHTAB_GA_ID', 'G-MB594XNJ6N')  # Google Analytics 4, потік «Масштаб — сайт» (10.12); порожньо — вимкнено
GA = f'<meta name="ga-id" content="{GA_ID}">' if GA_ID else ''  # сам лічильник вмикає site.js і лише після згоди на cookies (Юрій 23.12)
MAIL = 'redaktor@maschtab.com'  # пошта на сайті: лише ці дві адреси, без телефону й поштової адреси (Юрій 23.12)
ADMIN_MAIL = os.environ.get('MASCHTAB_ADMIN_MAIL', 'admin@maschtab.com')  # порожньо — рядки з цією адресою не виводяться
DOCS_DATE = '24 грудня 2026 року'  # з якого дня діють умови й політика конфіденційності; оновити разом зі зміною текстів
OWNER_UA = 'ТОВ «Масштаб Україна»'; OWNER_EN = 'Maschtab Ukraine LLC'; EDRPOU = '46466012'
DOCS = [  # (адреса, файл у pages/, заголовок) — сторінки про власника і правила, затверджені Юрієм 23.12
    ('/vykhidni-dani/', 'vykhidni-dani.html', 'Вихідні дані та власник'), ('/redaktsiina-polityka/', 'redaktsiina-polityka.html', 'Редакційна політика'),
    ('/pravo-na-vidpovid/', 'pravo-na-vidpovid.html', 'Право на відповідь і спростування'), ('/umovy/', 'umovy.html', 'Умови користування'),
    ('/vykorystannia-materialiv/', 'vykorystannia-materialiv.html', 'Правила використання матеріалів'), ('/konfidentsiinist/', 'konfidentsiinist.html', 'Політика конфіденційності'),
    ('/cookies/', 'cookies.html', 'Cookies на maschtab.com'), ('/reklama/', 'reklama.html', 'Реклама і партнерські матеріали'), ('/kontakty/', 'kontakty.html', 'Контакти'),
]
EDITOR = os.environ.get('MASCHTAB_EDITOR', '')  # Юрій 23.12: на сайті лише посада «головний редактор»; ім'я — через цю змінну
EN_DELAY = int(os.environ.get('MASCHTAB_EN_DELAY_MIN', '7')) * 60  # Юрій 10.12: EN виходить через кілька хвилин після UA, а не однією пачкою


def get(url, tries=3):
    for i in range(tries):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': UA}), timeout=30).read()
        except Exception as ex:
            if i == tries - 1: raise
            time.sleep(2 + i * 3)


# ---------- розбір сторінки t.me/s ----------
class TG(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True); self.posts = []; self.cur = None; self.depth = 0; self.intext = 0; self.buf = []
    def handle_starttag(self, tag, a):
        a = dict(a); cls = a.get('class', '')
        if tag == 'div' and 'tgme_widget_message ' in cls + ' ' and a.get('data-post'):
            self.cur = {'id': int(a['data-post'].split('/')[-1]), 'photo': None, 'html': '', 'dt': None}; self.posts.append(self.cur)
        if not self.cur: return
        if tag == 'a' and 'tgme_widget_message_photo_wrap' in cls and not self.cur['photo']:
            m = re.search(r"url\('([^']+)'\)", a.get('style', ''))
            if m: self.cur['photo'] = m.group(1)
        if tag == 'i' and 'tgme_widget_message_video_thumb' in cls and not self.cur['photo']:
            m = re.search(r"url\('([^']+)'\)", a.get('style', ''))
            if m: self.cur['photo'] = m.group(1); self.cur['video'] = True
        if tag == 'time' and a.get('datetime') and not self.cur['dt']: self.cur['dt'] = a['datetime']
        if tag == 'div' and 'tgme_widget_message_text' in cls and not self.intext:
            self.intext = 1; self.buf = []; return
        if self.intext:
            if tag == 'div': self.intext += 1
            if tag == 'br': self.buf.append('\n'); return
            attrs = ''.join(f' {k}="{e(v or "")}"' for k, v in a.items() if k == 'href')
            self.buf.append(f'<{tag}{attrs}>')
    def handle_endtag(self, tag):
        if self.intext:
            if tag == 'div':
                self.intext -= 1
                if not self.intext:
                    if not self.cur['html']: self.cur['html'] = ''.join(self.buf)
                    return
            self.buf.append(f'</{tag}>')
    def handle_data(self, d):
        if self.intext: self.buf.append(e(d, quote=False))


def strip(s): return html.unescape(re.sub(r'<[^>]+>', '', s)).strip()


def parse_post(p):
    h = p['html']
    if 'Джерело:' not in h or not p['dt']: return None  # дайджести, опитування, службові пости
    m = re.match(r'\s*<b>(.*?)</b>', h, re.S)
    if not m: return None
    title = strip(m.group(1)); rest = h[m.end():]
    k = rest.find('Джерело:'); k = rest.rfind('<i>', 0, k) if rest.rfind('<i>', 0, k) >= 0 else k
    body = strip(rest[:k]); tail = rest[k:]
    links = re.findall(r'<a href="([^"]+)"[^>]*>(.*?)</a>', tail, re.S)
    src_link, src_name = (html.unescape(links[0][0]), strip(links[0][1])) if links else ('', '')
    photo_by = photo_link = ''
    fm = re.search(r'Фото:\s*(?:</i>)?\s*<a href="([^"]+)"[^>]*>(.*?)</a>', tail, re.S)
    if fm: photo_link, photo_by = html.unescape(fm.group(1)), strip(fm.group(2))
    tags = re.findall(r'#([\wʼ\'’-]+)', strip(tail))
    dt = datetime.datetime.fromisoformat(p['dt'])
    return {'id': p['id'], 'title': title, 'body': body, 'src': src_name, 'link': src_link, 'photo_by': photo_by,
            'photo_link': photo_link, 'tags': tags, 'ts': dt.timestamp(), 'tg_photo': p['photo'], 'video': p.get('video', False)}


def fetch(max_pages, known):
    out, before = [], None
    for _ in range(max_pages):
        url = f'https://t.me/s/{CHANNEL}' + (f'?before={before}' if before else '')
        try: raw = get(url).decode('utf-8', 'replace')
        except Exception as ex: print('fetch fail', url, ex); break
        t = TG(); t.feed(raw)
        if not t.posts: break
        ids = [p['id'] for p in t.posts]
        for p in t.posts:
            q = parse_post(p)
            if q: out.append(q)
        before = min(ids)
        if known and before <= max(known): break  # дійшли до вже відомого
        if before <= 1: break
        time.sleep(1)
    return out


# ---------- рубрики з журналу конвеєра ----------
def rubric_map():
    m = {}
    f = os.path.join(PIPE, 'post_log.jsonl')
    if os.path.exists(f):
        for line in open(f, encoding='utf-8'):
            try: r = json.loads(line)
            except Exception: continue
            if r.get('ok') and r.get('msg') and r.get('rubric'): m[int(r['msg'])] = r['rubric']
    return m


KW = [('Війна', r'ЗСУ|ППО|обстріл|дрон|ракет|фронт|окупант|Генштаб|удар|атак|бойов|полон|мобіліз|ТЦК|Сили оборони|ворог|шахед'),
      ('Енергетика', r'енерг|світл|відключ|Укренерго|ДТЕК|газ|НЕК|електро|тариф'),
      ('Київ', r'Київ|КМДА|Кличк'), ('Офіційно', r'Кабмін|уряд|постанов|указ|Верховна Рада|Рада ухвалила|закон|НБУ|міністерств|Мін[а-яі]+ |Офіс Президента|Зеленськ'),
      ('Економіка', r'економ|гривн|курс|бюджет|ВВП|інфляц|податк|банк|бізнес|ціни|експорт'),
      ('Спорт', r'матч|збірн|чемпіон|футбол|турнір|олімпі|спортсмен|тенніс|бокс'),
      ('Наука і технології', r'AI|ШІ|штучн|технолог|Дія|цифров|смартфон|Apple|Google|OpenAI|кібер|науков|дослідж|вчені|NASA|космос|телескоп|медицин|вакцин|лікуванн|рак |ДНК|ген[иі]в'),
      ('Політика', r'Трамп|ЄС|НАТО|переговор|санкц|Путін|Венс|Рубіо|вибор|парламент|Мадяр|Орбан|Польщ|президент')]


TAGR = {r.lower(): r for r in RUB}
TAGR.update({k: 'Наука і технології' for k in ('технології', 'наука', 'наукаітехнології', 'наука_і_технології', 'медицина')})


def guess(p):
    for t in p.get('tags') or []:
        if t.lower() in TAGR: return TAGR[t.lower()]
    t = p['title'] + ' ' + p['body']
    for r, rx in KW:
        if re.search(rx, t): return r
    return 'Суспільство'


# ---------- зображення ----------
def save_image(p):
    from PIL import Image, ImageStat
    os.makedirs(os.path.join(OUT, 'img'), exist_ok=True)
    big = os.path.join(OUT, 'img', f"{p['id']}.jpg"); sm = os.path.join(OUT, 'img', f"{p['id']}_s.jpg")
    if os.path.exists(big) and os.path.exists(sm): return
    raw = os.path.join(DATA, 'raw', f"{p['id']}.jpg"); os.makedirs(os.path.dirname(raw), exist_ok=True)
    if not os.path.exists(raw):
        if not p.get('tg_photo'): return
        try: open(raw, 'wb').write(get(p['tg_photo']))
        except Exception as ex: print('img fail', p['id'], ex); return
    try: im = Image.open(raw).convert('RGB')
    except Exception as ex: print('img bad', p['id'], ex); os.remove(raw); return
    W, H = im.size
    # Картка з фото: заголовок і плашка займають нижні ~33%. Для сайту беремо чисте фото над ними (16:9).
    # Текстова картка (render у post.py): синій градієнт від (30,79,214), у кутку без тексту.
    c = ImageStat.Stat(im.crop((int(W * .01), int(H * .01), int(W * .045), int(H * .06))))
    flat = sum(c.stddev) / 3 < 8 and abs(c.mean[0] - 30) < 25 and abs(c.mean[1] - 79) < 30 and c.mean[2] > 170
    if flat or p.get('video'): pic = im; p['kind'] = 'text' if flat else 'photo'
    else:
        ch = min(int(W * 9 / 16), int(H * 0.66)); pic = im.crop((0, 0, W, ch)); p['kind'] = 'photo'
    pic.thumbnail((1280, 1280)); pic.save(big, 'JPEG', quality=84, optimize=True, progressive=True)
    s = pic.copy(); s.thumbnail((560, 560)); s.save(sm, 'JPEG', quality=80, optimize=True)


def smart_crop(im, ratio=16 / 9):
    """Кроп під 16:9 з урахуванням облич: голова й підборіддя не обрізаються. Без облич: тримаємо верхню третину."""
    W, H = im.size; faces = []
    try:
        import cv2, numpy as np
        g = cv2.cvtColor(np.array(im), cv2.COLOR_RGB2GRAY)
        cc = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
        faces = [f for f in cc.detectMultiScale(g, 1.1, 6, minSize=(max(24, W // 25),) * 2)]
    except Exception:
        pass
    if W / H > ratio:  # широке: ріжемо боки
        tw = int(H * ratio); cx = W / 2
        if faces:
            x0 = min(f[0] for f in faces); x1 = max(f[0] + f[2] for f in faces); cx = (x0 + x1) / 2
        l = int(max(0, min(cx - tw / 2, W - tw))); return im.crop((l, 0, l + tw, H))
    th = int(W / ratio)
    if faces:
        y0 = min(f[1] for f in faces); y1 = max(f[1] + f[3] for f in faces)
        y0 -= int((y1 - y0) * .45); y1 += int((y1 - y0) * .35)  # маківка й підборіддя з запасом
        top = (y0 + y1) / 2 - th / 2 if y1 - y0 <= th else y0
    else:
        top = H * .3 - th / 2
    top = int(max(0, min(top, H - th))); return im.crop((0, top, W, top + th))


def save_pics(p, pic):
    os.makedirs(os.path.join(OUT, 'img'), exist_ok=True)
    pic.thumbnail((1280, 1280)); pic.save(os.path.join(OUT, 'img', f"{p['id']}.jpg"), 'JPEG', quality=84, optimize=True, progressive=True)
    s = pic.copy(); s.thumbnail((560, 560)); s.save(os.path.join(OUT, 'img', f"{p['id']}_s.jpg"), 'JPEG', quality=80, optimize=True)


TME_RE = re.compile(r'^https://t\.me/(?:s/)?([A-Za-z0-9_]+)/(\d+)')


def orig_image(p):
    """Чисте фото з першоджерела (Telegram-пост джерела) замість обрізаної картки нашого каналу."""
    if p.get('kind') != 'photo' or p.get('alt_done') or p.get('orig_done') or p.get('video') in (True, 'True'): return
    m = TME_RE.match(p.get('photo_link') or p.get('link') or '')
    if not m: p['orig_done'] = 'none'; return
    from PIL import Image
    try:
        html = get(f'https://t.me/{m.group(1)}/{m.group(2)}?embed=1&mode=tme').decode('utf-8', 'ignore')
        u = re.search(r"tgme_widget_message_photo_wrap[^>]*background-image:url\('([^']+)'\)", html)
        if not u: p['orig_done'] = 'none'; return
        raw = os.path.join(DATA, 'raw', f"{p['id']}_orig.jpg"); os.makedirs(os.path.dirname(raw), exist_ok=True)
        open(raw, 'wb').write(get(u.group(1))); im = Image.open(raw).convert('RGB')
    except Exception as ex:
        print('orig img fail', p['id'], ex); p['orig_tries'] = p.get('orig_tries', 0) + 1
        if p['orig_tries'] >= 3: p['orig_done'] = 'fail'
        return
    if min(im.size) < 300: p['orig_done'] = 'small'; return
    save_pics(p, smart_crop(im)); p['orig_done'] = 'ok'


def alt_image(p):
    """Фото, підібране редакцією для поста з текстовою карткою (канал довгих версій, рядок «Фото:»)."""
    a = p.get('alt_photo')
    if not a or p.get('alt_done') == a['url'] or p.get('kind') == 'photo' and not p.get('alt_done'): return
    from PIL import Image
    raw = os.path.join(DATA, 'raw', f"{p['id']}_alt.jpg"); os.makedirs(os.path.dirname(raw), exist_ok=True)
    try:
        open(raw, 'wb').write(get(a['url'])); im = Image.open(raw).convert('RGB')
    except Exception as ex:
        print('alt img fail', p['id'], ex); p['alt_tries'] = p.get('alt_tries', 0) + 1
        if p['alt_tries'] >= 4: p['alt_done'] = a['url']
        return
    save_pics(p, smart_crop(im))
    p['kind'] = 'photo'; p['alt_done'] = a['url']; p['alt_by'] = a['by']; p['alt_link'] = a['link']


# ---------- сховище новин двигуна (Юрій 09.12: спочатку сайт, потім Telegram) ----------
STORE = os.environ.get('MASCHTAB_STORE', '')


def store_posts():
    """Новини зі сховища двигуна (/var/lib/maschtab/news.db) у форматі сайту. Порожньо, якщо сховища немає."""
    if not STORE or not os.path.exists(STORE): return []
    import sqlite3
    try:
        c = sqlite3.connect(f'file:{STORE}?mode=ro', uri=True, timeout=10)
        try: rows = c.execute('select id, ts, data, photo, tg_msg from news').fetchall()
        finally: c.close()
    except Exception as ex: print('store read fail', ex); return []
    out = []
    for sid, ts, data, photo, tg_msg in rows:
        d = json.loads(data)
        p = {'id': sid, 'store': True, 'ts': ts, 'title': d['title'], 'body': d['body'], 'src': d.get('src', ''), 'link': d.get('link', ''),
             'rubric': d.get('rubric'), 'tags': re.findall(r'#([\wʼ\'’-]+)', d.get('tags') or ''), 'tg': tg_msg, 'store_photo': photo,
             'photo_by': d.get('photoBy') or (d.get('src', '') if photo else ''), 'photo_link': d.get('photoUrl') or (f"https://t.me/{d.get('img_id') or d.get('id')}" if photo and d.get('id') else ''),
             'orig_done': 'store', 'long_tried': True}
        links = d.get('links') or []
        if links: p['article_url'] = links[0]
        L = d.get('long')
        if L: p['long'] = {'lede': L['lede'], 'bullets': L['bullets'][:3], 'paragraphs': L['paragraphs'], 'seo_description': L.get('seo') or L['lede'][:160], 'model': 'engine'}
        if d.get('modified'): p['modified'] = d['modified']; p['corrections'] = d.get('corrections', [])
        E = d.get('en')
        if d.get('author'): p['author'] = d['author']  # матеріал людини з адмінки: підпис замість мітки «AI»
        if d.get('hidden'): p['hidden'] = True  # знято з публікації в адмінці
        if E: p['en'] = {'title': E['headline'], 'lede': E['lede'], 'bullets': E.get('points', [])[:3], 'paragraphs': E['paragraphs'], 'seo_description': E.get('seo') or E['lede'][:160]}
        out.append(p)
    return out


def store_summaries():
    """Опубліковані «Підсумки дня» зі сховища: [{day, title, intro, items, published}], новіші першими."""
    if not STORE or not os.path.exists(STORE): return []
    import sqlite3
    try:
        c = sqlite3.connect(f'file:{STORE}?mode=ro', uri=True, timeout=10)
        try: rows = c.execute("select day, data, published from summaries where status='published' order by day desc").fetchall()
        finally: c.close()
    except Exception as ex: print('summaries read skip', ex); return []
    return [dict(json.loads(d), day=k, published=pub) for k, d, pub in rows]


def drop_hidden(db, st):
    """Знімає з сайту новини, приховані в адмінці: прибирає їх з бази, видаляє сторінки UA/EN і фото, викидає з «Підсумків дня».
    Повертає номери знятих новин. Після відновлення в адмінці сторінки збираються заново."""
    ids = {p['id'] for p in st if p.get('hidden')}
    for i in ids:
        db.pop(i, None)
        for d in (os.path.join(OUT, 'news', str(i)), os.path.join(OUT, 'en', 'news', str(i))): shutil.rmtree(d, ignore_errors=True)
        for f in (f'{i}.jpg', f'{i}_s.jpg'):
            try: os.remove(os.path.join(OUT, 'img', f))
            except FileNotFoundError: pass
    for S in SUMS: S['items'] = [x for x in S['items'] if x.get('id') not in ids]
    return ids


def store_image(p):
    """Чисте фото, яке двигун обрав для новини, -> /img/<id>.jpg (кроп 16:9 з обличчями)."""
    big = os.path.join(OUT, 'img', f"{p['id']}.jpg")
    if not p.get('store_photo'): p['kind'] = 'text'; return
    if os.path.exists(big): p['kind'] = 'photo'; return
    from PIL import Image
    try: save_pics(p, smart_crop(Image.open(p['store_photo']).convert('RGB'))); p['kind'] = 'photo'
    except Exception as ex: print('store img fail', p['id'], ex); p['kind'] = 'text'


# ---------- Втрати ворога (Генштаб ЗСУ) ----------
NUMW = {'один': 1, 'одного': 1, 'одну': 1, 'одна': 1, 'два': 2, 'дві': 2, 'двох': 2, 'три': 3, 'трьох': 3, 'чотири': 4, 'чотирьох': 4, "п’ять": 5, "п'ять": 5, 'шість': 6, 'сім': 7, 'вісім': 8, "дев’ять": 9, "дев'ять": 9, 'десять': 10}
LOSS_KEYS = [('Особовий склад', 'personnel_units', r'склали\s+([\d\s]+)\s+ос'), ('Танки', 'tanks', r'(\S+)\s+танк'),
             ('ББМ', 'armoured_fighting_vehicles', r'(\S+)\s+бойов\w*\s+броньован'), ('Артсистеми', 'artillery_systems', r'(\S+)\s+артилерійськ'),
             ('РСЗВ', 'mlrs', r'(\S+)\s+реактивн'), ('ППО', 'aa_warfare_systems', r'(\S+)\s+засоб\w*\s+ППО'),
             ('БпЛА', 'uav_systems', r'(\S+)\s+безпілотн'), ('Автотехніка', 'vehicles_fuel_tanks', r'(\S+)\s+одиниц\w*\s+автомобільн')]


def num(x):
    x = x.strip().replace('\xa0', '').replace(' ', '')
    return int(x) if x.isdigit() else NUMW.get(x.lower())


def losses():
    f = os.path.join(DATA, 'losses.json')
    old = json.load(open(f, encoding='utf-8')) if os.path.exists(f) else {}
    if old.get('fetched', 0) > time.time() - 3600: return old
    res = dict(old); res['fetched'] = time.time()
    try:  # загальні цифри: відкритий API на даних Генштабу
        d = json.loads(get('https://russianwarship.rip/api/v2/statistics/latest', 1))['data']
        res.update({'date': d['date'], 'total': d['stats'], 'inc': d['increase'], 'src': 'api'})
    except Exception as ex:
        print('losses api fail', ex)
        try:  # запасний варіант: денні втрати з тексту зведення Генштабу
            raw = get('https://t.me/s/GeneralStaffZSU').decode('utf-8', 'replace')
            for m in reversed(list(re.finditer(r'tgme_widget_message_text[^>]*>(.*?)</div>', raw, re.S))):
                t = html.unescape(re.sub(r'<[^>]+>', ' ', m.group(1)))
                if 'втрати російських загарбників склали' in t:
                    dm = re.search(r'станом на 08:00 (\d\d\.\d\d\.\d{4})', t); inc = {}
                    for _, k, rx in LOSS_KEYS:
                        mm = re.search(rx, t)
                        if mm and num(mm.group(1)) is not None: inc[k] = num(mm.group(1))
                    if inc: res.update({'date': dm.group(1) if dm else '', 'inc': inc, 'total': None, 'src': 'tg'})
                    break
        except Exception as ex2: print('losses tg fail', ex2)
    json.dump(res, open(f, 'w', encoding='utf-8'), ensure_ascii=False)
    return res


LOSS_EN = {'Особовий склад': 'Personnel', 'Танки': 'Tanks', 'ББМ': 'Armoured vehicles', 'Артсистеми': 'Artillery systems', 'РСЗВ': 'MLRS',
           'ППО': 'Air defence systems', 'БпЛА': 'Drones (UAVs)', 'Автотехніка': 'Vehicles and fuel tanks'}


def losses_box(en=False):
    L = LOSSES
    if not L or not L.get('inc'): return ''
    fmt = lambda v: f'{v:,}'.replace(',', '\u202f')
    rows = ''
    for name, k, _ in LOSS_KEYS:
        inc = L['inc'].get(k); tot = (L.get('total') or {}).get(k)
        if inc is None and tot is None: continue
        rows += f'<div><span>{LOSS_EN.get(name, name) if en else name}</span><b>{fmt(tot) if tot is not None else ""} <small>+{fmt(inc or 0)}</small></b></div>'
    if en:
        note = 'past 24 hours' if not L.get('total') else 'total / past 24 hours'
        return (f'<div class="box"><h3>Russian losses <span class="note">as of {e(str(L.get("date", "")))}</span></h3><div class="in"><div class="losses">{rows}</div>'
                f'<span class="note">{note} · Source: <a href="https://t.me/GeneralStaffZSU" rel="noopener">General Staff of the Armed Forces of Ukraine</a></span></div></div>')
    note = 'за добу' if not L.get('total') else 'загалом / за добу'
    return (f'<div class="box"><h3>Втрати ворога <span class="note">на {e(str(L.get("date", "")))}</span></h3><div class="in"><div class="losses">{rows}</div>'
            f'<span class="note">{note} · Джерело: <a href="https://t.me/GeneralStaffZSU" rel="noopener">Генштаб ЗСУ</a></span></div></div>')


LOSSES = {}


# ---------- HTML ----------
def kyiv(ts): return datetime.datetime.fromtimestamp(ts, KYIV)
def hm(ts): return kyiv(ts).strftime('%H:%M')
def dmy(ts): d = kyiv(ts); return f'{d.day} {MONTHS[d.month - 1]} {d.year}, {d:%H:%M}'
def url(p): return f"/news/{p['id']}/"
def rurl(r): return f"/{RUB[r][1]}/" if r in RUB else '/'
def lede(b):
    m = re.match(r'(.+?[.!?])(\s|$)', b, re.S); return (m.group(1) if m else b)[:260]
def img(p, small=False, cls='img'):
    if p.get('kind') == 'photo':
        return f'<img class="{cls}" src="/img/{p["id"]}{"_s" if small else ""}.jpg" alt="" loading="lazy" decoding="async">'
    return f'<div class="{cls} ph"><strong>{e(p.get("title", ""))}</strong><span>MASCHTAB<b>.</b></span><em>{e(p.get("rubric", ""))}</em></div>'


CSS = open(os.path.join(ROOT, 'site.css'), encoding='utf-8').read() if os.path.exists(os.path.join(ROOT, 'site.css')) else ''
_JS = open(os.path.join(ROOT, 'site.js'), encoding='utf-8').read() if os.path.exists(os.path.join(ROOT, 'site.js')) else ''
ASSET_V = hashlib.md5((CSS + _JS).encode()).hexdigest()[:8]  # змінюється лише разом із site.css / site.js
SEARCH_ICON = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5 21 21"/></svg>'
def dkey(ts): return kyiv(ts).strftime('%Y-%m-%d')
def day_url(k): return f'/arkhiv/{k}/'
def en_day_url(k): return f'/en/archive/{k}/'
def day_title(k):
    d = datetime.date.fromisoformat(k); return f'{d.day} {MONTHS[d.month - 1]} {d.year}'
def ddm(ts): d = kyiv(ts); return f'{d.day} {MONTHS[d.month - 1]}, {d:%H:%M}'


def mailto(a): return f'<a href="mailto:{a}">{a}</a>'


def page(title, body, desc='', canon='/', og_img=None, active=None, ogtype='website', head=''):
    nav = ''.join(f'<a href="/{s}/" class="{"on " if active == n else ""}{"war" if n == "Війна" else ""}">{n}</a>' for n, s, *_ in RUBRICS)
    now = datetime.datetime.now(KYIV)
    og = f'<meta property="og:image" content="{SITE}{og_img}">' if og_img else f'<meta property="og:image" content="{SITE}/og.png">'
    return f'''<!doctype html><html lang="uk"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)}</title><meta name="description" content="{e(desc)}"><meta name="robots" content="max-image-preview:large"><link rel="canonical" href="{SITE}{canon}">{head}
<meta property="og:type" content="{ogtype}"><meta property="og:title" content="{e(title)}"><meta property="og:description" content="{e(desc)}"><meta property="og:url" content="{SITE}{canon}">{og}
<meta property="og:site_name" content="Maschtab"><meta name="twitter:card" content="summary_large_image">
<link rel="alternate" type="application/rss+xml" title="Maschtab" href="/rss.xml"><link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Unbounded:wght@500;700;800&family=Golos+Text:wght@400;500;600;700&family=JetBrains+Mono:wght@400;600&display=swap">
<link rel="stylesheet" href="/site.css?v={ASSET_V}">{GA}</head><body>
<header class="top"><div class="wrap">
<div class="utility"><span class="mono" id="today">{DAYS[now.weekday()]}, {now.day} {MONTHS[now.month - 1]} {now.year}</span><span class="mono" id="fx"></span>
<span class="sp"><a class="send" href="/nadislaty-novynu/">Надіслати новину</a><a href="https://t.me/{CHANNEL}" rel="noopener">Telegram</a><span class="lang"><b>UA</b><a href="/en/">EN</a></span></span></div>
<div class="brand"><a href="/"><div class="logo">MASCHTAB<span>.</span></div><div class="scale" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i><em>1 : 1 УКРАЇНА</em></div></a>
<div class="actions"><a class="btn icon" href="/poshuk/" aria-label="Пошук">{SEARCH_ICON}<span>Пошук</span></a><a class="btn" href="/strichka/">Уся стрічка</a><a class="btn" href="/arkhiv/">Архів</a><a class="btn primary" href="https://t.me/{CHANNEL}" rel="noopener">Підписатися</a></div></div>
<nav class="sections" aria-label="Розділи"><a href="/" class="{"on" if active == "home" else ""}">Головне</a><a href="/pidsumky/" class="{"on" if active == "summary" else ""}">Підсумки дня</a>{nav}</nav>
</div></header>
{body}
<footer><div class="wrap">
<div><h4>MASCHTAB.</h4><p>Новини України і світу. Масштабно і перевірено.</p><p>Тексти готують AI-автори як рерайт з обов'язковим посиланням на першоджерело. Редакція щодня вибірково перевіряє опубліковані новини.</p></div>
<div><h4>Розділи</h4><p>{" · ".join(f'<a href="/{s}/">{n}</a>' for n, s, *_ in RUBRICS)}</p></div>
<div><h4>Редакція</h4><p><a href="/redaktsiya/">Редакція</a> · <a href="/pro-nas/">Про нас</a> · <a href="/kontakty/">Контакти</a></p><p><a href="/redaktsiina-polityka/">Редакційна політика</a> · <a href="/pravo-na-vidpovid/">Право на відповідь</a></p><p><a href="/yak-my-pratsiuiemo/">Як ми працюємо з AI</a> · <a href="/yak-my-pratsiuiemo/#vypravlennia">Виправлення</a></p><p><a href="/arkhiv/">Архів новин</a> · <a href="/poshuk/">Пошук</a></p></div>
<div><h4>Ми в мережах</h4><p><a href="https://t.me/{CHANNEL}">Telegram @{CHANNEL}</a></p><p><a href="/rss.xml">RSS</a></p></div>
<div class="owner"><p>«Масштаб» (maschtab.com) — онлайн-медіа. Власник і видавець: {OWNER_UA}, код ЄДРПОУ {EDRPOU}, м. Київ. Редакція: {mailto(MAIL)}</p>
<p><a href="/vykhidni-dani/">Вихідні дані</a> · <a href="/umovy/">Умови користування</a> · <a href="/vykorystannia-materialiv/">Правила використання матеріалів</a> · <a href="/konfidentsiinist/">Конфіденційність</a> · <a href="/cookies/">Cookies</a> · <a href="/reklama/">Реклама</a></p>
<p>© {now.year} {OWNER_UA}</p></div>
</div></footer>
<script src="/site.js?v={ASSET_V}" defer></script></body></html>'''


def feed_li(p):
    return (f'<li><time>{hm(p["ts"])}</time><a href="{url(p)}"><span class="tag">{e(p["rubric"].upper())}</span>{e(p["title"])}'
            f'<span class="src">за {e(p["src"])}</span></a></li>')


def card(p, small=True):
    return (f'<article class="card"><a href="{url(p)}">{img(p, small)}<h3>{e(p["title"])}</h3></a>'
            f'<div class="meta">{hm(p["ts"])} · за {e(p["src"])}</div></article>')


def byline(p):
    """Підпис під заголовком: ім'я журналіста для матеріалів з адмінки, інакше мітка AI."""
    return f'<span class="who">Автор: {e(p["author"])}</span>' if p.get('author') else who(p['rubric'])


def srcline(p):
    if p.get('author') and not p.get('link'): return f'Автор: {e(p["author"])} · {hm(p["ts"])}'
    return f'{"За матеріалами" if p.get("author") else "Рерайт за матеріалами"}: <a href="{eu(p["link"])}" rel="noopener nofollow" target="_blank">{e(p["src"])}</a> · {hm(p["ts"])}'


def who(r):
    if not SHOW_AUTHORS or r not in RUB: return '<span class="who"><span class="ai">AI</span> рерайт з посиланням на джерело</span>'
    _, _, ini, name = RUB[r]; return f'<span class="who"><span class="ava">{ini}</span>{name} <span class="ai">AI</span></span>'


def home(posts):
    latest = posts[:10]; day = [p for p in posts if p['ts'] > time.time() - 86400]
    off = [p for p in posts if p['rubric'] == 'Офіційно'][:4]
    with_pic = [p for p in posts[:40] if p.get('kind') == 'photo']
    lead = with_pic[0] if with_pic else posts[0]
    minis = [p for p in with_pic[1:] if p['id'] != lead['id']][:4]
    used = {lead['id']} | {p['id'] for p in minis}
    hrs = datetime.datetime.now(KYIV).replace(minute=0, second=0, microsecond=0)
    nhour = sum(1 for p in posts if kyiv(p['ts']) >= hrs)
    b = f'''<div class="ticker"><div class="wrap"><b>ОСТАННЄ</b><a href="{url(posts[0])}"><span>{hm(posts[0]["ts"])} · {e(posts[0]["title"])}</span></a></div></div>
<main><div class="wrap"><div class="topzone">
<section class="feed feedtop" aria-label="Стрічка новин"><h3>Стрічка <small>оновлено {datetime.datetime.now(KYIV):%H:%M}</small></h3>
<div class="hourbar"><span>{hrs:%H}:00–{(hrs + datetime.timedelta(hours=1)):%H}:00</span>{"<i></i>" * min(nhour, 20)}{"<i class=o></i>" * max(0, 20 - nhour)}<span>{nhour} новин</span></div>
<ol>{"".join(feed_li(p) for p in latest)}</ol><a class="more" href="/strichka/">Уся стрічка · {len(day)} новин за добу →</a></section>'''
    if off:
        b += f'''<section class="block official-top"><div class="block-head"><h2>Офіційно</h2>{who("Офіційно")}<a class="all" href="/ofitsiyno/">Усі →</a></div>
<div class="official"><ul>{"".join(f'<li><span class="src">{e(p["src"].upper())}</span><a href="{url(p)}">{e(p["title"])}</a><span class="chip">{hm(p["ts"])}</span></li>' for p in off)}</ul></div></section>'''
    b += f'''</div><a class="promo" href="https://t.me/{CHANNEL}" rel="noopener"><b>Масштаб у Telegram</b><span>Новини щохвилини, дайджест «Найважливіше» о 08:00, 14:00 і 20:00, опитування двічі на день</span><span class="cta">@{CHANNEL}</span></a>
<div class="home"><div style="min-width:0"><section class="lead"><article><a href="{url(lead)}"><div class="fig">{img(lead)}</div>
<div class="kicker{" red" if lead["rubric"] == "Війна" else ""}" style="margin-top:12px">{e(lead["rubric"])}</div><h1>{e(lead["title"])}</h1></a><p>{e(lede(lead["body"]))}</p>
<div class="srcline">{srcline(lead)}</div></article>
<div class="side-leads">{"".join(f'<article class="mini"><a href="{url(p)}">{img(p, True, "img sq")}</a><div><div class="kicker">{e(p["rubric"])}</div><h3><a href="{url(p)}">{e(p["title"])}</a></h3></div></article>' for p in minis)}</div></section>'''
    for r, slug, *_ in RUBRICS:
        if r == 'Офіційно': continue
        pool = [p for p in posts if p['rubric'] == r and p['id'] not in used][:8]
        items = sorted(sorted(pool, key=lambda p: p.get('kind') != 'photo')[:3], key=lambda p: -p['ts'])
        if not items: continue
        used |= {p['id'] for p in items}
        b += f'''<section class="block"><div class="block-head"><h2>{r}</h2>{who(r)}<a class="all" href="/{slug}/">Усі →</a></div><div class="cards">{"".join(card(p) for p in items)}</div></section>'''
    b += '</div>' + rail(posts) + '</div></div></main>'
    return b


def latest_box(posts, cur=None):
    rec = [p for p in posts if p['id'] != (cur or {}).get('id')][:6]
    return f'''<div class="box"><h3>Головне зараз</h3><div class="in">{"".join(f'<div><span class="mono" style="color:var(--muted)">{hm(p["ts"])}</span> <a href="{url(p)}">{e(p["title"])}</a></div>' for p in rec)}</div></div>'''


def rail(posts, cur=None, live=False):
    # live=True: сторінка збирається один раз (новина, день архіву), тому «Втрати» і «Головне зараз» site.js підтягує свіжими з /live.json
    L, R = (' data-live="losses"', ' data-live="latest"') if live else ('', '')
    return f'''<aside class="rail"><div{L}>{losses_box()}</div><div class="box"><h3>Курс НБУ <span class="note" id="fxdate"></span></h3><div class="in" id="fxbox"><span class="note">Завантаження…</span></div></div>
<div class="tg"><b>Новини першими</b><span>Підпишіться на Telegram-канал @{CHANNEL}: 20 новин щогодини, цілодобово</span><a class="btn" href="https://t.me/{CHANNEL}" rel="noopener">Відкрити Telegram</a></div>
<div{R}>{latest_box(posts, cur)}</div></aside>'''


def has_img(p): return p.get('kind') == 'photo' or os.path.exists(os.path.join(OUT, 'img', f"{p['id']}.jpg"))


ORG = {'@type': 'NewsMediaOrganization', 'name': 'Maschtab', 'url': f'{SITE}/', 'logo': {'@type': 'ImageObject', 'url': f'{SITE}/og.png'},
       'legalName': OWNER_UA, 'email': MAIL}

EDITOR_LD = {'editor': {'@type': 'Person', 'name': EDITOR, 'url': f'{SITE}/redaktsiya/'}} if EDITOR else {}


def news_ld(p, headline, desc, lang, canon, ts):
    """Розмітка NewsArticle для Google: автор — редакція, редакторка — людина, дата зміни після виправлень."""
    mod = max(ts, p.get('modified') or 0)
    author = ({'@type': 'Person', 'name': p['author'], 'worksFor': ORG} if p.get('author') else
              {'@type': 'Organization', 'name': 'Редакція Maschtab' if lang == 'uk' else 'Maschtab newsroom', 'url': f'{SITE}/redaktsiya/'})
    return ldj({'@context': 'https://schema.org', '@type': 'NewsArticle', 'headline': headline[:110], 'description': desc,
                       'datePublished': kyiv(ts).isoformat(), 'dateModified': kyiv(mod).isoformat(),
                       'mainEntityOfPage': {'@type': 'WebPage', '@id': f'{SITE}{canon}'},
                       'image': [f'{SITE}/img/{p["id"]}.jpg' if has_img(p) else f'{SITE}/og.png'],
                       'author': author,
                       **EDITOR_LD,
                       'publisher': ORG, **({'isBasedOn': p['link']} if p.get('link') else {}), 'inLanguage': lang})


def site_ld():
    """Розмітка організації і сайту на головній: посилання на редакційні політики (прозорість для Google News)."""
    org = dict(ORG, **{'@context': 'https://schema.org', 'sameAs': [f'https://t.me/{CHANNEL}'],
                       'publishingPrinciples': f'{SITE}/yak-my-pratsiuiemo/', 'correctionsPolicy': f'{SITE}/yak-my-pratsiuiemo/#vypravlennia',
                       'ethicsPolicy': f'{SITE}/redaktsiina-polityka/', 'verificationFactCheckingPolicy': f'{SITE}/yak-my-pratsiuiemo/#perevirka',
                       'actionableFeedbackPolicy': f'{SITE}/yak-my-pratsiuiemo/#vypravlennia', 'masthead': f'{SITE}/redaktsiya/',
                       'ownershipFundingInfo': f'{SITE}/vykhidni-dani/'})
    web = {'@context': 'https://schema.org', '@type': 'WebSite', 'name': 'Maschtab', 'url': f'{SITE}/', 'inLanguage': 'uk',
           'potentialAction': {'@type': 'SearchAction', 'target': f'{SITE}/poshuk/?q={{search_term_string}}', 'query-input': 'required name=search_term_string'}}
    return ''.join(f'<script type="application/ld+json">{ldj(x)}</script>' for x in (org, web))


def corrections_html(p, en=False):
    cs = p.get('corrections') or []
    if not cs: return ''
    h = 'Corrections' if en else 'Виправлення'
    rows = ''.join(f'<li>{en_dt(c["at"]) if en else dmy(c["at"])}: {e(c["note"])}</li>' for c in cs)
    return f'<div class="sources"><h4>{h}</h4><ul>{rows}</ul></div>'


def sources_html(p, L):
    if p.get('author') and not p.get('link'): return ''  # власний матеріал без зовнішнього джерела
    full = f'<li><a href="{eu(p["article_url"])}" rel="noopener nofollow" target="_blank">Повний текст першоджерела</a></li>' if L and p.get('article_url') else ''
    check = '' if p.get('author') else '\n<div class="check"><span>✓ рерайт, не копія</span><span>✓ посилання на першоджерело</span></div>'
    return f'<div class="sources"><h4>Джерело</h4><ol><li><a href="{eu(p["link"])}" rel="noopener nofollow" target="_blank">{e(p["src"])}</a>, {dmy(p["ts"])}</li>{full}</ol>{check}</div>'


def article(p, posts, rel=None):
    r = p['rubric']; paras = [x.strip() for x in re.split(r'\n\s*\n|\n', p['body']) if x.strip()]
    L = p.get('long'); tldr = ''; lede_html = ''
    if L:
        paras = L['paragraphs']
        lede_html = f'<p class="lede">{e(L["lede"])}</p>'
        tldr = '<div class="tldr"><b>КОРОТКО</b><ul>' + ''.join(f'<li>{e(x)}</li>' for x in L['bullets']) + '</ul></div>' if L['bullets'] else ''
    if rel is None: rel = [q for q in posts if q['rubric'] == r and q['id'] != p['id']][:3]
    photo = ''
    if p.get('kind') == 'photo':
        by, link = (p['alt_by'], p['alt_link']) if p.get('alt_by') else (p['photo_by'], p['photo_link'])
        cap = f'Фото: <a href="{eu(link)}" rel="noopener nofollow" target="_blank">{e(by)}</a>' if by else 'Ілюстрація: Maschtab'
        photo = f'<div class="fig" style="margin-top:16px">{img(p)}</div><div class="caption">{cap}</div>'
    tg = f'https://t.me/{CHANNEL}/{p["tg"]}' if p.get('tg') else (f'https://t.me/{CHANNEL}' if p.get('store') else f'https://t.me/{CHANNEL}/{p["id"]}')
    share = f'https://t.me/share/url?url={SITE}{url(p)}'
    desc = (L or {}).get('seo_description') or lede(p['body'])
    ld = news_ld(p, p['title'], desc, 'uk', url(p), p['ts'])
    sources = sources_html(p, L)
    upd = f'<span class="mono">Оновлено {dmy(p["modified"])}</span>' if p.get('modified') else ''
    b = f'''<main><div class="wrap"><div class="article"><article style="min-width:0">
<div class="crumbs"><a href="/">Головна</a> / <a href="{rurl(r)}">{e(r)}</a> / <a href="{day_url(dkey(p["ts"]))}">{day_title(dkey(p["ts"]))}</a></div><h1>{e(p["title"])}</h1>{lede_html}
<div class="art-meta"><span class="byline" style="margin:0">{byline(p)}</span><span class="mono">{dmy(p["ts"])}</span>{upd}
<span class="share"><a href="{share}" rel="noopener" target="_blank">Поділитися в TG</a><a href="{tg}" rel="noopener" target="_blank">Пост у каналі</a></span></div>
{photo}<div class="body" style="margin-top:18px">{tldr}{"".join(f"<p>{e(x)}</p>" for x in paras)}
{sources}{corrections_html(p)}
{f'<div class="block"><div class="block-head"><h2>Читайте також</h2></div><div class="cards">{"".join(card(q) for q in rel)}</div></div>' if rel else ''}
</div></article>{rail(posts, p, live=True)}</div></div></main><script type="application/ld+json">{ld}</script>'''
    hl =f'<link rel="alternate" hreflang="uk" href="{SITE}{url(p)}"><link rel="alternate" hreflang="en" href="{SITE}{en_url(p)}">' if p.get('en_live') else ''
    return page(f'{p["title"]} | Maschtab', b, desc, url(p), f'/img/{p["id"]}.jpg' if has_img(p) else None, r, 'article', hl)


FIRST = 150  # перша сторінка стрічки/рубрики: 30 карток + 120 рядків


def page_url(base, n): return base if n == 1 else f'{base}storinka/{n}/'


def n_pages(items): return min(MAX_PAGES, 1 + max(0, -(-(len(items) - FIRST) // PER_PAGE)))


def page_items(items, n): return items[:FIRST] if n == 1 else items[FIRST + (n - 2) * PER_PAGE:FIRST + (n - 1) * PER_PAGE]


def pager(base, n, total, en=False):
    """Навігація «Новіші / Старіші» + номери сторінок; остання сторінка веде в архів за датами."""
    if total <= 1 and not en: return f'<nav class="pager"><a class="arch" href="/arkhiv/">Архів за датами →</a></nav>'
    T = ('← Newer', 'Older →', 'Archive by date →', '/en/archive/', 'page') if en else ('← Новіші', 'Старіші →', 'Архів за датами →', '/arkhiv/', 'сторінка')
    nums = sorted({1, 2, n - 2, n - 1, n, n + 1, n + 2, total - 1, total} & set(range(1, total + 1)))
    out, prev = [], 0
    for k in nums:
        if k - prev > 1: out.append('<span class="gap">…</span>')
        out.append(f'<b aria-current="page">{k}</b>' if k == n else f'<a href="{page_url(base, k)}">{k}</a>'); prev = k
    left = f'<a class="nav" href="{page_url(base, n - 1)}" rel="prev">{T[0]}</a>' if n > 1 else ''
    right = f'<a class="nav" href="{page_url(base, n + 1)}" rel="next">{T[1]}</a>' if n < total else f'<a class="nav" href="{T[3]}">{T[2]}</a>'
    return f'<nav class="pager" aria-label="{T[4]}">{left}<span class="nums">{"".join(out)}</span>{right}<a class="arch" href="{T[3]}">{T[2]}</a></nav>'


def day_groups(items, li, en=False):
    """Рядки стрічки, розбиті за днями з підзаголовком дати."""
    out, cur = [], None
    for p in items:
        k = dkey(p['ts'])
        if k != cur:
            if cur: out.append('</ol>')
            d = datetime.date.fromisoformat(k)
            t = f'{d.day} {MON_EN[d.month - 1]} {d.year}' if en else f'{day_title(k)}, {DAYS[d.weekday()].lower()}'
            out.append(f'<h4 class="dayhead"><a href="{en_day_url(k) if en else day_url(k)}">{t}</a></h4><ol>'); cur = k
        out.append(li(p))
    if cur: out.append('</ol>')
    return ''.join(out)


def listing(title, items, active, canon, desc, n=1):
    total = n_pages(items); its = page_items(items, n)
    head = f'<div class="block-head"><h2>{e(title)}</h2>{who(active) if active in RUB else ""}{f"<span class=pgno>сторінка {n} з {total}</span>" if n > 1 else ""}</div>'
    if n == 1:
        inner = f'''<div class="cards">{"".join(card(p) for p in its[:30])}</div>
{f'<section class="feed" style="margin-top:24px"><h3>Раніше</h3><ol>{"".join(feed_li(p) for p in its[30:])}</ol></section>' if len(its) > 30 else ''}'''
    else:
        inner = f'<section class="feed days">{day_groups(its, feed_li)}</section>'
    b = f'''<main><div class="wrap"><div class="home"><div style="min-width:0"><div class="block" style="margin-top:20px">{head}
{inner}{pager(canon, n, total)}</div></div>{rail(items)}</div></div></main>'''
    t = title if n == 1 else f'{title}, сторінка {n} | Maschtab'
    return page(t, b, desc if n == 1 else f'{desc} — сторінка {n}', page_url(canon, n), None, active)


# ---------- архів за датами ----------
def by_day(items):
    d = {}
    for p in items: d.setdefault(dkey(p['ts']), []).append(p)
    return d  # ключі — 'YYYY-MM-DD', новини всередині — від новіших до старіших


def calendar(days, en=False):
    """Календар: місяці від новіших; у клітинці дня — посилання і кількість новин."""
    months = {}
    for k, v in days.items(): months.setdefault(k[:7], {})[int(k[8:])] = len(v)
    wd = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'] if en else ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Нд']
    today = datetime.datetime.now(KYIV).date()
    out = []
    for m in sorted(months, reverse=True):
        y, mo = int(m[:4]), int(m[5:]); first = datetime.date(y, mo, 1)
        nd = (datetime.date(y + mo // 12, mo % 12 + 1, 1) - first).days
        cells = ['<span class="cal-e"></span>'] * first.weekday()
        for d in range(1, nd + 1):
            k = f'{m}-{d:02d}'; c = months[m].get(d); cls = ' today' if datetime.date(y, mo, d) == today else ''
            cells.append(f'<a class="cal-d{cls}" href="{en_day_url(k) if en else day_url(k)}"><b>{d}</b><small>{c}</small></a>' if c
                         else f'<span class="cal-d off{cls}"><b>{d}</b></span>')
        name = f'{MON_EN[mo - 1]} {y}' if en else f'{MONTHS_NOM[mo - 1]} {y}'
        out.append(f'<section class="cal"><h3>{name} <small>{sum(months[m].values())} {"stories" if en else "новин"}</small></h3>'
                   f'<div class="cal-g">{"".join(f"<span class=cal-w>{w}</span>" for w in wd)}{"".join(cells)}</div></section>')
    return ''.join(out)


def jump_form(en=False, val=''):
    t = ('Go to date', 'Go') if en else ('Перейти до дати', 'Показати')
    return (f'<form class="jump" data-jump="{"/en/archive/" if en else "/arkhiv/"}"><label>{t[0]} <input type="date" name="d" value="{val}" required></label>'
            f'<button class="btn" type="submit">{t[1]}</button></form>')


def summary_url(k): return f'/pidsumky/{k}/'


def summary_page(S, posts, prev=None, nxt=None):
    def one(x):
        tag = f' <small class="mono">{e(x["rubric"])}</small>' if x.get('rubric') else ''
        return f'<li><a href="/news/{x["id"]}/">{e(x["line"])}</a>{tag}</li>'
    li = ''.join(one(x) for x in S['items'])
    canon = summary_url(S['day']); ts = S.get('published') or time.time()
    ld = ldj({'@context': 'https://schema.org', '@type': 'NewsArticle', 'headline': S['title'][:110], 'description': S['intro'][:300],
                     'datePublished': kyiv(ts).isoformat(), 'dateModified': kyiv(ts).isoformat(), 'mainEntityOfPage': {'@type': 'WebPage', '@id': f'{SITE}{canon}'},
                     'image': [f'{SITE}/og.png'], 'author': {'@type': 'Organization', 'name': 'Редакція Maschtab', 'url': f'{SITE}/redaktsiya/'},
                     **EDITOR_LD, 'publisher': ORG, 'inLanguage': 'uk'})
    nav = (f'<nav class="pager daynav">{f"<a class=nav href={summary_url(prev)} rel=prev>← {day_title(prev)}</a>" if prev else "<span></span>"}'
           f'<a class=nav href="/pidsumky/">Усі підсумки</a>{f"<a class=nav href={summary_url(nxt)} rel=next>{day_title(nxt)} →</a>" if nxt else "<span></span>"}</nav>')
    b = (f'<main><div class="wrap"><div class="article"><article style="min-width:0"><div class="crumbs"><a href="/">Головна</a> / <a href="/pidsumky/">Підсумки дня</a></div>'
         f'<h1>{e(S["title"])}</h1><p class="lede">{e(S["intro"])}</p>'
         f'<div class="art-meta"><span class="who"><span class="ai">AI</span> добірка редакції, {"перевірка: " + e(S.get("editor") or EDITOR) if S.get("editor") or EDITOR else "перевірено редактором"}</span><span class="mono">{dmy(ts)}</span></div>'
         f'<div class="body" style="margin-top:18px"><ol>{li}</ol><p>Кожен пункт веде на повну новину з посиланням на першоджерело. <a href="{day_url(S["day"])}">Усі новини за цей день →</a></p></div>{nav}'
         f'</article>{rail(posts)}</div></div></main><script type="application/ld+json">{ld}</script>')
    return page(f'{S["title"]} | Maschtab', b, S['intro'][:160], canon, None, 'summary', 'article')


def summaries_index(sums, posts):
    li = ''.join(f'<li><a href="{summary_url(S["day"])}"><b>{e(S["title"])}</b></a><br>{e(S["intro"])}</li>' for S in sums)
    b = (f'<main><div class="wrap"><div class="article"><article class="body" style="min-width:0"><h1 style="font-family:var(--f-display);margin:22px 0 14px">Підсумки дня</h1>'
         f'<p>Щовечора — головне за день у 10–15 пунктах. Добірку готує AI з новин сайту, перевіряє редакторка.</p><ul class="sumlist">{li}</ul></article>{rail(posts)}</div></div></main>')
    return page('Підсумки дня | Maschtab', b, 'Головні новини дня в одному списку: щоденні підсумки Maschtab.', '/pidsumky/', None, 'summary')


def archive_index(posts, days):
    b = f'''<main><div class="wrap"><div class="home"><div style="min-width:0"><div class="block" style="margin-top:20px"><div class="block-head"><h2>Архів новин</h2><span class="pgno">{len(posts)} новин з {day_title(min(days))}</span></div>
<p class="arch-note">Усі новини Maschtab за датами. Оберіть день у календарі або <a href="/poshuk/">знайдіть новину пошуком</a>.</p>{jump_form()}
<div class="cals">{calendar(days)}</div></div></div>{rail(posts)}</div></div></main>'''
    return page('Архів новин | Maschtab', b, 'Архів новин Maschtab за датами: усі новини України і світу день за днем.', '/arkhiv/', None, None)


def day_nav(k, keys, en=False):
    i = keys.index(k)  # keys — від новіших до старіших
    newer = keys[i - 1] if i > 0 else None; older = keys[i + 1] if i + 1 < len(keys) else None
    u = en_day_url if en else day_url
    dt = (lambda x: f'{int(x[8:])} {MON_EN[int(x[5:7]) - 1]}') if en else (lambda x: f'{int(x[8:])} {MONTHS[int(x[5:7]) - 1]}')
    return (f'<nav class="pager daynav">{f"<a class=nav href={u(older)} rel=prev>← {dt(older)}</a>" if older else "<span></span>"}'
            f'<a class="arch" href="{"/en/archive/" if en else "/arkhiv/"}">{"All dates" if en else "Усі дати"}</a>'
            f'{f"<a class=nav href={u(newer)} rel=next>{dt(newer)} →</a>" if newer else "<span></span>"}</nav>')


def archive_day(k, items, keys, posts):
    d = datetime.date.fromisoformat(k)
    secs = ''
    for r, slug, *_ in RUBRICS:
        its = [p for p in items if p['rubric'] == r]
        if not its: continue
        secs += (f'<section class="block" id="r-{slug}"><div class="block-head"><h2><a href="/{slug}/">{r}</a></h2><span class="pgno">{len(its)}</span></div>'
                 f'<div class="feed"><ol>{"".join(feed_li(p) for p in its)}</ol></div></section>')
    chips = ''.join(f'<a href="#r-{slug}">{r} <small>{c}</small></a>' for r, slug, *_ in RUBRICS if (c := sum(1 for p in items if p['rubric'] == r)))
    b =f'''<main><div class="wrap"><div class="home"><div style="min-width:0"><div class="block" style="margin-top:20px">
<div class="crumbs"><a href="/">Головна</a> / <a href="/arkhiv/">Архів</a> / {day_title(k)}</div>
<div class="block-head"><h2>Новини {day_title(k)}, {DAYS[d.weekday()].lower()}</h2><span class="pgno">{len(items)} новин</span></div>
<div class="chips">{chips}</div>{day_nav(k, keys)}</div>{secs}{day_nav(k, keys)}{jump_form(val=k)}</div>{rail(posts, live=True)}</div></div></main>'''
    return page(f'Новини {day_title(k)} | Архів Maschtab', b, f'Усі новини Maschtab за {day_title(k)}: {len(items)} новин за рубриками.', day_url(k), None, None)


# ---------- пошук (статичний індекс + JS) ----------
def search_shards(items, en=False):
    """Індекс пошуку, по файлу на місяць: [id, хвилини від 1970, рубрика, заголовок, джерело]."""
    rub = [r for r, *_ in RUBRICS]; shards = {}
    for p in items:
        t = p['en']['title'] if en else p['title']
        shards.setdefault(kyiv(p['ts']).strftime('%Y-%m'), []).append([p['id'], int(p['ts'] // 60), rub.index(p['rubric']) if p['rubric'] in rub else -1, t, src_en(p['src']) if en else p['src']])
    return shards


def search_page(posts):
    b = f'''<main><div class="wrap"><div class="home"><div style="min-width:0"><div class="block" style="margin-top:20px"><div class="block-head"><h2>Пошук новин</h2></div>
<form class="search" id="sform" role="search"><input type="search" name="q" id="q" placeholder="Наприклад: Укренерго відключення" autocomplete="off" required>
<select name="r" id="sr"><option value="">Усі рубрики</option>{"".join(f'<option value="{i}">{n}</option>' for i, (n, *_) in enumerate(RUBRICS))}</select><button class="btn primary" type="submit">Шукати</button></form>
<p class="arch-note" id="sstat">Пошук за заголовками всіх новин Maschtab, від найновіших. Шукати за датою — в <a href="/arkhiv/">архіві</a>.</p>
<div class="feed" id="sres" hidden><ol></ol></div><p style="text-align:center"><button class="btn" id="smore" hidden>Шукати далі в старіших новинах</button></p>
</div></div>{rail(posts)}</div></div></main><script src="/search.js?v={ASSET_V}" defer></script>'''
    return page('Пошук | Maschtab', b, 'Пошук новин на Maschtab', '/poshuk/', None, None)


# ---------- карта сайту ----------
def sitemap_files(posts, days, ens, en_days):
    """sitemap.xml — індекс; новини — окремими файлами по місяцях (ліміт Google — 50 000 адрес у файлі)."""
    def lm(ts): return kyiv(ts).strftime('%Y-%m-%dT%H:%M:%S%z')[:-2] + ':' + kyiv(ts).strftime('%z')[-2:]
    files = {}
    static = ['/', '/strichka/', '/arkhiv/', '/poshuk/', '/pro-nas/', '/redaktsiya/', '/yak-my-pratsiuiemo/', '/en/', '/en/latest/', '/en/archive/'] + [u for u, *_ in DOCS] + [f'/{s}/' for _, s, *_ in RUBRICS]
    static += [day_url(k) for k in days] + [en_day_url(k) for k in en_days] + (['/pidsumky/'] + [summary_url(S['day']) for S in SUMS] if SUMS else [])
    files['/sitemaps/pages.xml'] = ''.join(f'<url><loc>{SITE}{u}</loc></url>' for u in static)
    months = {}
    for p in posts:
        m = kyiv(p['ts']).strftime('%Y-%m'); mod = max(p['ts'], p.get('modified') or 0)
        months.setdefault(m, []).append(f'<url><loc>{SITE}{url(p)}</loc><lastmod>{lm(mod)}</lastmod></url>')
    for p in ens:
        m = kyiv(p['ts']).strftime('%Y-%m'); mod = max(p['ts'], p.get('modified') or 0)
        months.setdefault(m, []).append(f'<url><loc>{SITE}{en_url(p)}</loc><lastmod>{lm(mod)}</lastmod></url>')
    for m, us in months.items(): files[f'/sitemaps/news-{m}.xml'] = ''.join(us)
    out = {k: f'<?xml version="1.0" encoding="utf-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{v}</urlset>' for k, v in files.items()}
    # Google News: лише новини за останні 48 годин
    cut = time.time() - 172800
    gn = ''.join(f'<url><loc>{SITE}{url(p)}</loc><news:news><news:publication><news:name>Maschtab</news:name><news:language>uk</news:language></news:publication>'
                 f'<news:publication_date>{lm(p["ts"])}</news:publication_date><news:title>{e(p["title"])}</news:title></news:news></url>' for p in posts if p['ts'] > cut)
    gn += ''.join(f'<url><loc>{SITE}{summary_url(S["day"])}</loc><news:news><news:publication><news:name>Maschtab</news:name><news:language>uk</news:language></news:publication>'
                  f'<news:publication_date>{lm(S["published"])}</news:publication_date><news:title>{e(S["title"])}</news:title></news:news></url>' for S in SUMS if (S.get('published') or 0) > cut)
    out['/sitemaps/google-news.xml'] = f'<?xml version="1.0" encoding="utf-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">{gn}</urlset>'
    gn_en = ''.join(f'<url><loc>{SITE}{en_url(p)}</loc><news:news><news:publication><news:name>Maschtab</news:name><news:language>en</news:language></news:publication>'
                    f'<news:publication_date>{lm(p["ts"])}</news:publication_date><news:title>{e(p["en"]["title"])}</news:title></news:news></url>' for p in ens if p['ts'] > cut)
    out['/sitemaps/google-news-en.xml'] = f'<?xml version="1.0" encoding="utf-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">{gn_en}</urlset>'
    idx = ''.join(f'<sitemap><loc>{SITE}{k}</loc></sitemap>' for k in sorted(out, reverse=True))
    out['/sitemap.xml'] = f'<?xml version="1.0" encoding="utf-8"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{idx}</sitemapindex>'
    return out


def page_src(name):
    """HTML сторінки з pages/: службові коментарі і рядки «ЗАПОВНИТИ» на сайт не потрапляють."""
    lines = open(os.path.join(ROOT, 'pages', name), encoding='utf-8').read().splitlines()
    s = '\n'.join(l for l in lines if 'ЗАПОВНИТИ' not in l and not l.lstrip().startswith('<!--') and (ADMIN_MAIL or '{ADMIN}' not in l))
    return s.replace('{EDITOR}', f' — {e(EDITOR)}' if EDITOR else '').replace('{MAIL}', mailto(MAIL)).replace('{ADMIN}', mailto(ADMIN_MAIL)).replace('{DATE}', DOCS_DATE)


def static_page(title, inner, canon):
    return page(f'{title} | Maschtab', f'<main><div class="wrap"><div class="article"><article class="body doc" style="min-width:0"><h1 style="font-family:var(--f-display);margin:22px 0 14px">{e(title)}</h1>{inner}</article></div></div></main>', title, canon)


MAN = {}  # шлях → підпис уже записаної версії (data/built.json): незмінні сторінки не переписуються
STATS = {'written': 0, 'skipped': 0}


def full_path(path):
    return os.path.join(OUT, path.strip('/'), 'index.html') if not path.endswith(('.xml', '.txt', '.html', '.json')) else os.path.join(OUT, path.strip('/'))


def sig_of(*parts): return TPL + ':' + hashlib.md5(json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


def is_fresh(path, sig):
    return not FULL and MAN.get(path) == sig and os.path.exists(full_path(path))


def write(path, s, sig=None):
    """Записує сторінку, лише якщо вона змінилась. sig — підпис вхідних даних (тоді вміст не порівнюється)."""
    sig = sig or TPL + ':' + hashlib.md5(s.encode()).hexdigest()
    full = full_path(path)
    if MAN.get(path) == sig and os.path.exists(full): STATS['skipped'] += 1; return False
    os.makedirs(os.path.dirname(full), exist_ok=True)
    tmp = full + '.tmp'; open(tmp, 'w', encoding='utf-8').write(s); os.replace(tmp, full)
    MAN[path] = sig; STATS['written'] += 1; return True


def rss(posts):
    items = ''.join(f'<item><title>{e(p["title"])}</title><link>{SITE}{url(p)}</link><guid>{SITE}{url(p)}</guid><category>{e(p["rubric"])}</category>'
                    f'<pubDate>{datetime.datetime.fromtimestamp(p["ts"], datetime.timezone.utc):%a, %d %b %Y %H:%M:%S +0000}</pubDate><description>{e(p["body"])}</description></item>' for p in posts[:60])
    return f'<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel><title>Maschtab</title><link>{SITE}/</link><description>Новини України і світу</description><language>uk</language>{items}</channel></rss>'


# ---------- English edition (/en/) ----------
RUB_EN = {'Війна': 'War', 'Політика': 'Politics', 'Офіційно': 'Official', 'Економіка': 'Economy', 'Енергетика': 'Energy', 'Київ': 'Kyiv',
          'Суспільство': 'Society', 'Життя': 'Life', 'Технології': 'Science & Tech', 'Наука і технології': 'Science & Tech', 'Спорт': 'Sport'}
MON_EN = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
def en_url(p): return f"/en/news/{p['id']}/"
def en_dt(ts): d = kyiv(ts); return f'{d.day} {MON_EN[d.month - 1]} {d.year}, {d:%H:%M} Kyiv time'


def en_page(title, body, desc, canon, og_img=None, ua=None, ogtype='website'):
    now = datetime.datetime.now(KYIV)
    og = f'{SITE}{og_img}' if og_img else f'{SITE}/og.png'
    alt = f'<link rel="alternate" hreflang="uk" href="{SITE}{ua}"><link rel="alternate" hreflang="en" href="{SITE}{canon}">' if ua else ''
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)}</title><meta name="description" content="{e(desc)}"><meta name="robots" content="max-image-preview:large"><link rel="canonical" href="{SITE}{canon}">{alt}
<meta property="og:type" content="{ogtype}"><meta property="og:title" content="{e(title)}"><meta property="og:description" content="{e(desc)}"><meta property="og:url" content="{SITE}{canon}"><meta property="og:image" content="{og}">
<meta property="og:site_name" content="Maschtab"><meta property="og:locale" content="en_US"><meta name="twitter:card" content="summary_large_image">
<link rel="alternate" type="application/rss+xml" title="Maschtab English" href="/en/rss.xml"><link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Unbounded:wght@500;700;800&family=Golos+Text:wght@400;500;600;700&family=JetBrains+Mono:wght@400;600&display=swap">
<link rel="stylesheet" href="/site.css?v={ASSET_V}">{GA}</head><body>
<header class="top"><div class="wrap">
<div class="utility"><span class="mono" id="today">{now:%A}, {now.day} {MON_EN[now.month - 1]} {now.year}</span>
<span class="sp"><a href="https://t.me/{CHANNEL}" rel="noopener">Telegram</a><span class="lang"><a href="{ua or "/"}">UA</a><b>EN</b></span></span></div>
<div class="brand"><a href="/en/"><div class="logo">MASCHTAB<span>.</span></div><div class="scale" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i><em>1 : 1 UKRAINE</em></div></a>
<div class="actions"><a class="btn icon" href="/en/search/" aria-label="Search">{SEARCH_ICON}<span>Search</span></a><a class="btn" href="/en/latest/">All stories</a><a class="btn" href="/en/archive/">Archive</a></div></div>
<nav class="sections" aria-label="Sections"><a href="/en/" class="{"on" if canon == "/en/" else ""}">Top stories</a>{"".join(f'<a href="/en/#{s}" class="{"war" if n == "Війна" else ""}">{RUB_EN.get(n, n)}</a>' for n, s, *_ in RUBRICS if n != "Офіційно")}<a href="/">Українською</a></nav>
</div></header>
{body}
<footer><div class="wrap">
<div><h4>MASCHTAB.</h4><p>News from Ukraine and the world, in English.</p><p>Stories are AI-assisted rewrites with a mandatory link to the original source. The newsroom spot-checks published stories every day.</p></div>
<div><h4>Edition</h4><p><a href="/">Ukrainian edition</a> · <a href="/redaktsiya/">Newsroom &amp; contacts</a></p><p><a href="/en/archive/">Archive</a> · <a href="/en/search/">Search</a></p><p><a href="/en/rss.xml">RSS</a></p></div>
<div><h4>Follow</h4><p><a href="https://t.me/{CHANNEL}">Telegram @{CHANNEL} (Ukrainian)</a></p></div>
<div class="owner"><p>Maschtab (maschtab.com) is an online media outlet owned and published by {OWNER_EN} (EDRPOU code {EDRPOU}), Kyiv, Ukraine. Newsroom: {mailto(MAIL)}</p>
<p>In Ukrainian: <a href="/vykhidni-dani/">Publisher details</a> · <a href="/pravo-na-vidpovid/">Right of reply</a> · <a href="/umovy/">Terms</a> · <a href="/konfidentsiinist/">Privacy</a> · <a href="/cookies/">Cookies</a> · <a href="/kontakty/">Contacts</a></p>
<p>© {now.year} {OWNER_EN}</p></div>
</div></footer><script src="/site.js?v={ASSET_V}" defer></script></body></html>'''


def en_img(p, small=False, cls='img'):
    if p.get('kind') == 'photo':
        return img(p, small, cls)
    return f'<div class="{cls} ph"><strong>{e(p["en"]["title"])}</strong><span>MASCHTAB<b>.</b></span><em>{e(RUB_EN.get(p.get("rubric", ""), ""))}</em></div>'


def en_card(p):
    E = p['en']
    return (f'<article class="card"><a href="{en_url(p)}">{en_img(p, True)}<h3>{e(E["title"])}</h3></a>'
            f'<div class="meta">{hm(p["ts"])} · {RUB_EN.get(p["rubric"], "")} · via {e(src_en(p["src"]))}</div></article>')


SRC_EN = {'Українська правда': 'Ukrainska Pravda', 'Економічна правда': 'Ekonomichna Pravda', 'Інтерфакс-Україна': 'Interfax-Ukraine', 'Суспільне': 'Suspilne',
          'Укрінформ': 'Ukrinform', 'УНІАН': 'UNIAN', 'Радіо Свобода': 'Radio Svoboda', 'Громадське': 'Hromadske', 'Цензор.НЕТ': 'Censor.net',
          'Новини.LIVE': 'Novyny.LIVE', 'Володимир Зеленський': 'Volodymyr Zelensky', 'Офіс Президента': 'Office of the President',
          'Генштаб ЗСУ': 'General Staff of the Armed Forces', 'Міноборони': 'Ministry of Defence', 'ДСНС України': 'State Emergency Service',
          'Верховна Рада': 'Verkhovna Rada', 'Кабмін': 'Cabinet of Ministers', 'НБУ': 'National Bank of Ukraine', 'МЗС України': 'Foreign Ministry',
          'Київська ОВА': 'Kyiv Oblast Administration', 'КМВА': 'Kyiv City Military Administration', '24 Канал': 'Channel 24', '5 канал': 'Channel 5',
          'Еспресо': 'Espreso', 'Мінфін': 'Ministry of Finance', 'Міненерго': 'Ministry of Energy', 'НАБУ': 'NABU', 'СБУ': 'SBU', 'ДБР': 'State Bureau of Investigation'}
_TR = dict(zip('абвгґдезиіїйклмнопрстуфхцчшщьюяєжʼ’\'', ['a','b','v','h','g','d','e','z','y','i','i','i','k','l','m','n','o','p','r','s','t','u','f','kh','ts','ch','sh','shch','','iu','ia','ie','zh','','','']))


def src_en(s):
    if s in SRC_EN: return SRC_EN[s]
    if not re.search('[а-яіїєґА-ЯІЇЄҐ]', s): return s
    out = ''.join((_TR.get(c.lower(), c).capitalize() if c.isupper() else _TR.get(c, c)) for c in s)
    return out


def en_feed_li(p):
    return (f'<li><time>{hm(p["ts"])}</time><a href="{en_url(p)}"><span class="tag">{e(RUB_EN.get(p["rubric"], "").upper())}</span>{e(p["en"]["title"])}'
            f'<span class="src">via {e(src_en(p["src"]))}</span></a></li>')


def en_latest_box(items, cur=None):
    rec = [p for p in items if p['id'] != (cur or {}).get('id')][:6]
    return f'''<div class="box"><h3>Top now</h3><div class="in">{"".join(f'<div><span class="mono" style="color:var(--muted)">{hm(p["ts"])}</span> <a href="{en_url(p)}">{e(p["en"]["title"])}</a></div>' for p in rec)}</div></div>'''


def en_rail(items, cur=None, live=False):
    L, R = (' data-live="losses"', ' data-live="latest"') if live else ('', '')
    return f'''<aside class="rail"><div{L}>{losses_box(True)}</div>
<div class="tg"><b>News first</b><span>Our Telegram channel @{CHANNEL} publishes 20 stories an hour, around the clock (in Ukrainian).</span><a class="btn" href="https://t.me/{CHANNEL}" rel="noopener">Open Telegram</a></div>
<div{R}>{en_latest_box(items, cur)}</div></aside>'''


def en_home(items):
    if not items:
        return '<main><div class="wrap"><div class="article"><article class="body"><h1 style="font-family:var(--f-display);margin:22px 0 14px">The English edition starts today</h1><p>The first stories will appear here within the hour.</p></article></div></div></main>'
    day = [p for p in items if p['ts'] > time.time() - 86400]
    with_pic = [p for p in items[:30] if p.get('kind') == 'photo']
    lead = with_pic[0] if with_pic else items[0]
    minis = [p for p in with_pic[1:] if p['id'] != lead['id']][:4]
    used = {lead['id']} | {p['id'] for p in minis}
    off = [p for p in items if p['rubric'] == 'Офіційно'][:4]
    L = lead['en']
    b = f'''<div class="ticker"><div class="wrap"><b>LATEST</b><a href="{en_url(items[0])}"><span>{hm(items[0]["ts"])} · {e(items[0]["en"]["title"])}</span></a></div></div>
<main><div class="wrap"><div class="topzone">
<section class="feed feedtop" aria-label="News feed"><h3>Latest <small>updated {datetime.datetime.now(KYIV):%H:%M} Kyiv time</small></h3>
<ol>{"".join(en_feed_li(p) for p in items[:10])}</ol><a class="more" href="/en/latest/">All stories · {len(day)} in the past 24 hours →</a></section>'''
    if off:
        b += f'''<section class="block official-top"><div class="block-head"><h2>Official</h2></div>
<div class="official"><ul>{"".join(f'<li><span class="src">{e(src_en(p["src"]).upper())}</span><a href="{en_url(p)}">{e(p["en"]["title"])}</a><span class="chip">{hm(p["ts"])}</span></li>' for p in off)}</ul></div></section>'''
    b += f'''</div>
<div class="home"><div style="min-width:0"><section class="lead"><article><a href="{en_url(lead)}"><div class="fig">{en_img(lead)}</div>
<div class="kicker{" red" if lead["rubric"] == "Війна" else ""}" style="margin-top:12px">{e(RUB_EN.get(lead["rubric"], ""))}</div><h1>{e(L["title"])}</h1></a><p>{e(L["lede"])}</p>
<div class="srcline">Based on reporting by <a href="{eu(lead["link"])}" rel="noopener nofollow" target="_blank">{e(src_en(lead["src"]))}</a> · {hm(lead["ts"])}</div></article>
<div class="side-leads">{"".join(f'<article class="mini"><a href="{en_url(p)}">{en_img(p, True, "img sq")}</a><div><div class="kicker">{e(RUB_EN.get(p["rubric"], ""))}</div><h3><a href="{en_url(p)}">{e(p["en"]["title"])}</a></h3></div></article>' for p in minis)}</div></section>'''
    for r, slug, *_ in RUBRICS:
        if r == 'Офіційно': continue
        pool = [p for p in items if p['rubric'] == r and p['id'] not in used][:8]
        its = sorted(sorted(pool, key=lambda p: p.get('kind') != 'photo')[:3], key=lambda p: -p['ts'])
        if not its: continue
        used |= {p['id'] for p in its}
        b += f'''<section class="block" id="{slug}"><div class="block-head"><h2>{RUB_EN.get(r, r)}</h2><span class="who"><span class="ai">AI</span> rewrite with a link to the source</span></div><div class="cards">{"".join(en_card(p) for p in its)}</div></section>'''
    rest = [p for p in items if p['id'] not in used][:24]
    if rest:
        b += f'''<section class="block"><div class="block-head"><h2>More stories</h2></div><div class="cards">{"".join(en_card(p) for p in rest)}</div></section>'''
    b += '</div>' + en_rail(items) + '</div></div></main>'
    return b


def en_article(p, items, rel=None):
    E = p['en']; r = RUB_EN.get(p['rubric'], '')
    photo = ''
    if p.get('kind') == 'photo':
        by, link = (p['alt_by'], p['alt_link']) if p.get('alt_by') else (p['photo_by'], p['photo_link'])
        cap = f'Photo: <a href="{eu(link)}" rel="noopener nofollow" target="_blank">{e(by)}</a>' if by else 'Illustration: Maschtab'
        photo = f'<div class="fig" style="margin-top:16px">{en_img(p)}</div><div class="caption">{cap}</div>'
    tl = '<div class="tldr"><b>KEY POINTS</b><ul>' + ''.join(f'<li>{e(x)}</li>' for x in E['bullets']) + '</ul></div>' if E['bullets'] else ''
    if rel is None: rel = [q for q in items if q['id'] != p['id']][:3]
    k = dkey(p['ts']); d = datetime.date.fromisoformat(k)
    ld = news_ld(p, E['title'], E['seo_description'], 'en', en_url(p), p['ts'])
    upd = f'<span class="mono">Updated {en_dt(p["modified"])}</span>' if p.get('modified') else ''
    b = f'''<main><div class="wrap"><div class="article"><article style="min-width:0">
<div class="crumbs"><a href="/en/">Top stories</a> / {r} / <a href="{en_day_url(k)}">{d.day} {MON_EN[d.month - 1]} {d.year}</a></div><h1>{e(E["title"])}</h1><p class="lede">{e(E["lede"])}</p>
<div class="art-meta"><span class="who"><span class="ai">AI</span> rewrite with a link to the source</span><span class="mono">{en_dt(p["ts"])}</span>{upd}
<span class="share"><a href="{url(p)}">Українською</a></span></div>
{photo}<div class="body" style="margin-top:18px">{tl}{"".join(f"<p>{e(x)}</p>" for x in E["paragraphs"])}
<div class="sources"><h4>Source</h4><ol><li><a href="{eu(p["link"])}" rel="noopener nofollow" target="_blank">{e(src_en(p["src"]))}</a>, {en_dt(p["ts"])}</li></ol>
<div class="check"><span>✓ rewrite, not a copy</span><span>✓ link to the original source</span></div></div>{corrections_html(p, True)}
{f'<div class="block"><div class="block-head"><h2>More stories</h2></div><div class="cards">{"".join(en_card(q) for q in rel)}</div></div>' if rel else ''}
</div></article>{en_rail(items, p, live=True)}</div></div></main><script type="application/ld+json">{ld}</script>'''
    return en_page(f'{E["title"]} | Maschtab', b, E['seo_description'], en_url(p), f'/img/{p["id"]}.jpg' if p.get('kind') == 'photo' else None, url(p), 'article')


def en_rss(items):
    it = ''.join(f'<item><title>{e(p["en"]["title"])}</title><link>{SITE}{en_url(p)}</link><guid>{SITE}{en_url(p)}</guid>'
                 f'<pubDate>{datetime.datetime.fromtimestamp(p["ts"], datetime.timezone.utc):%a, %d %b %Y %H:%M:%S +0000}</pubDate><description>{e(p["en"]["lede"])}</description></item>' for p in items[:60])
    return f'<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel><title>Maschtab English</title><link>{SITE}/en/</link><description>News from Ukraine in English</description><language>en</language>{it}</channel></rss>'


def en_page_url(n): return '/en/latest/' if n == 1 else f'/en/latest/page/{n}/'


def en_listing(items, n=1):
    total = n_pages(items); its = page_items(items, n)
    if n == 1:
        inner = (f'<div class="cards">{"".join(en_card(p) for p in its[:30])}</div>'
                 + (f'<section class="feed" style="margin-top:24px"><h3>Earlier</h3><ol>{"".join(en_feed_li(p) for p in its[30:])}</ol></section>' if len(its) > 30 else ''))
    else:
        inner = f'<section class="feed days">{day_groups(its, en_feed_li, True)}</section>'
    pg = pager('/en/latest/', n, total, True).replace('/en/latest/storinka/', '/en/latest/page/')
    b = f'''<main><div class="wrap"><div class="home"><div style="min-width:0"><div class="block" style="margin-top:20px"><div class="block-head"><h2>All stories</h2>{f"<span class=pgno>page {n} of {total}</span>" if n > 1 else ""}</div>
{inner}{pg}</div></div>{en_rail(items)}</div></div></main>'''
    t = 'All stories | Maschtab' if n == 1 else f'All stories, page {n} | Maschtab'
    return en_page(t, b, 'All Maschtab stories in English, newest first.' + ('' if n == 1 else f' Page {n}.'), en_page_url(n))


def en_archive_index(items, days):
    b = f'''<main><div class="wrap"><div class="home"><div style="min-width:0"><div class="block" style="margin-top:20px"><div class="block-head"><h2>News archive</h2><span class="pgno">{len(items)} stories</span></div>
<p class="arch-note">Every Maschtab story in English, day by day. Pick a date or <a href="/en/search/">search the archive</a>.</p>{jump_form(True)}
<div class="cals">{calendar(days, True)}</div></div></div>{en_rail(items)}</div></div></main>'''
    return en_page('News archive | Maschtab', b, 'Maschtab English news archive by date.', '/en/archive/')


def en_archive_day(k, items, keys, all_items):
    d = datetime.date.fromisoformat(k); t = f'{d.day} {MON_EN[d.month - 1]} {d.year}'
    secs = ''
    for r, slug, *_ in RUBRICS:
        its = [p for p in items if p['rubric'] == r]
        if not its: continue
        secs += (f'<section class="block" id="r-{slug}"><div class="block-head"><h2>{RUB_EN.get(r, r)}</h2><span class="pgno">{len(its)}</span></div>'
                 f'<div class="feed"><ol>{"".join(en_feed_li(p) for p in its)}</ol></div></section>')
    chips = ''.join(f'<a href="#r-{slug}">{RUB_EN.get(r, r)} <small>{c}</small></a>' for r, slug, *_ in RUBRICS if (c := sum(1 for p in items if p['rubric'] == r)))
    b = f'''<main><div class="wrap"><div class="home"><div style="min-width:0"><div class="block" style="margin-top:20px">
<div class="crumbs"><a href="/en/">Top stories</a> / <a href="/en/archive/">Archive</a> / {t}</div>
<div class="block-head"><h2>News on {d:%A}, {t}</h2><span class="pgno">{len(items)} stories</span></div>
<div class="chips">{chips}</div>{day_nav(k, keys, True)}</div>{secs}{day_nav(k, keys, True)}{jump_form(True, k)}</div>{en_rail(all_items, live=True)}</div></div></main>'''
    return en_page(f'News on {t} | Maschtab archive', b, f'All Maschtab stories in English from {t}: {len(items)} stories by section.', en_day_url(k))


def en_search_page(items):
    b = f'''<main><div class="wrap"><div class="home"><div style="min-width:0"><div class="block" style="margin-top:20px"><div class="block-head"><h2>Search</h2></div>
<form class="search" id="sform" role="search" data-lang="en"><input type="search" name="q" id="q" placeholder="For example: Ukrenergo outages" autocomplete="off" required>
<select name="r" id="sr"><option value="">All sections</option>{"".join(f'<option value="{i}">{RUB_EN.get(n, n)}</option>' for i, (n, *_) in enumerate(RUBRICS))}</select><button class="btn primary" type="submit">Search</button></form>
<p class="arch-note" id="sstat">Searches the headlines of every Maschtab story in English, newest first. To browse by date, use the <a href="/en/archive/">archive</a>.</p>
<div class="feed" id="sres" hidden><ol></ol></div><p style="text-align:center"><button class="btn" id="smore" hidden>Search older stories</button></p>
</div></div>{en_rail(items)}</div></div></main><script src="/search.js?v={ASSET_V}" defer></script>'''
    return en_page('Search | Maschtab', b, 'Search Maschtab stories in English', '/en/search/')


SUMS = []


def build_site(posts):
    t0 = time.time()
    mf = os.path.join(DATA, 'built.json')
    if os.path.exists(mf) and not FULL:
        try: MAN.update(json.load(open(mf, encoding='utf-8')))
        except Exception as ex: print('built.json bad, rebuilding all', ex)
    for f in ('site.css', 'site.js', 'search.js', 'favicon.svg', 'og.png', 'robots.txt'):
        if os.path.exists(os.path.join(ROOT, f)): shutil.copy(os.path.join(ROOT, f), os.path.join(OUT, f))
    old_cut = time.time() - FROZEN_DAYS * 86400

    def need(path, p, mk_sig):
        """None — сторінка свіжа; інакше підпис для запису. Старі новини з уже зібраною сторінкою не перевіряються."""
        if not FULL and p['ts'] < old_cut and not p.get('modified') and (MAN.get(path) or '').startswith(TPL + ':') and os.path.exists(full_path(path)): return None
        sg = mk_sig()
        return None if is_fresh(path, sg) else sg

    def rel_sig(q): return [(x['id'], x['title'], x.get('kind'), x['ts'], x['src']) for x in q]
    write('/', page('Maschtab — новини України і світу', home(posts), 'Новини України і світу щохвилини: війна, політика, економіка, енергетика, Київ, офіційні рішення. Рерайт з посиланням на джерело.', '/', None, 'home', 'website', site_ld()))
    # сторінки всіх новин: «Читайте також» — три попередні новини рубрики, тож сторінка не змінюється, доки не змінилась сама новина
    by_rub = {}
    for p in posts:
        by_rub.setdefault(p['rubric'], []).append(p)
        p['en_live'] = bool(p.get('en')) and p['ts'] + EN_DELAY <= time.time()  # hreflang лише на вже опубліковану EN-версію
    for lst in by_rub.values():
        for i, p in enumerate(lst):
            rel = lst[i + 1:i + 4]
            sg = need(url(p), p, lambda: sig_of(p, rel_sig(rel)))
            if sg: write(url(p), article(p, posts, rel), sg)
    for r, slug, *_ in RUBRICS:
        items = by_rub.get(r, [])
        for n in range(1, n_pages(items) + 1):
            write(page_url(f'/{slug}/', n), listing(r, items, r, f'/{slug}/', f'{r}: останні новини на Maschtab', n))
    for n in range(1, n_pages(posts) + 1):
        write(page_url('/strichka/', n), listing('Уся стрічка', posts, None, '/strichka/', 'Усі новини Maschtab за часом', n))
    # архів за датами
    days = by_day(posts); keys = sorted(days, reverse=True)
    write('/arkhiv/', archive_index(posts, days))
    for i, k in enumerate(keys):
        its = days[k]; nb = keys[max(0, i - 1)] if i else None; ob = keys[i + 1] if i + 1 < len(keys) else None
        sg = sig_of('day', k, [(p['id'], p['title'], p['rubric'], p['ts'], p['src']) for p in its], nb, ob)
        if not is_fresh(day_url(k), sg): write(day_url(k), archive_day(k, its, keys, posts), sg)
    # пошук
    rub = [r for r, *_ in RUBRICS]
    sh = search_shards(posts)
    for m, rows in sh.items(): write(f'/search/uk/{m}.json', json.dumps(rows, ensure_ascii=False, separators=(',', ':')))
    write('/search/uk/index.json', json.dumps({'rub': rub, 'months': [[m, len(sh[m])] for m in sorted(sh, reverse=True)]}, ensure_ascii=False, separators=(',', ':')))
    write('/poshuk/', search_page(posts))
    write('/live.json', json.dumps({'losses': losses_box(), 'latest': latest_box(posts)}, ensure_ascii=False))
    write('/rss.xml', rss(posts))
    write('/pro-nas/', static_page('Про нас', page_src('pro-nas.html'), '/pro-nas/'))
    for u, f, t in DOCS: write(u, static_page(t, page_src(f), u))
    write('/redaktsiya/', static_page('Редакція і контакти', page_src('redaktsiya.html'), '/redaktsiya/'))
    write('/yak-my-pratsiuiemo/', static_page('Як ми працюємо', page_src('yak-my-pratsiuiemo.html'), '/yak-my-pratsiuiemo/'))
    write('/nadislaty-novynu/', static_page('Надіслати новину', page_src('nadislaty.html'), '/nadislaty-novynu/'))
    # «Підсумки дня»
    for i, S in enumerate(SUMS):
        nxt = SUMS[i - 1]['day'] if i else None; prev = SUMS[i + 1]['day'] if i + 1 < len(SUMS) else None
        write(summary_url(S['day']), summary_page(S, posts, prev, nxt))
    if SUMS: write('/pidsumky/', summaries_index(SUMS, posts))
    # English edition
    # EN виходить через EN_DELAY після UA: окремі копії з власним часом публікації
    now_ts = time.time()
    ens = [{**p, 'ts': p['ts'] + EN_DELAY} for p in posts if p.get('en') and p['ts'] + EN_DELAY <= now_ts]
    write('/en/', en_page('Maschtab — News from Ukraine in English', en_home(ens), 'Top news from Ukraine in English: war, politics, economy, energy. AI-assisted rewrites with links to original sources.', '/en/'))
    en_rub = {}
    for p in ens: en_rub.setdefault(p['rubric'], []).append(p)
    for lst in en_rub.values():
        for i, p in enumerate(lst):
            rel = lst[i + 1:i + 4]
            sg = need(en_url(p), p, lambda: sig_of('en', p, [(x['id'], x['en']['title'], x.get('kind'), x['ts'], x['src']) for x in rel]))
            if sg: write(en_url(p), en_article(p, ens, rel), sg)
    en_days = by_day(ens); en_keys = sorted(en_days, reverse=True)
    if ens:
        for n in range(1, n_pages(ens) + 1): write(en_page_url(n), en_listing(ens, n))
        write('/en/archive/', en_archive_index(ens, en_days))
        for i, k in enumerate(en_keys):
            its = en_days[k]; nb = en_keys[i - 1] if i else None; ob = en_keys[i + 1] if i + 1 < len(en_keys) else None
            sg = sig_of('enday', k, [(p['id'], p['en']['title'], p['rubric'], p['ts'], p['src']) for p in its], nb, ob)
            if not is_fresh(en_day_url(k), sg): write(en_day_url(k), en_archive_day(k, its, en_keys, ens), sg)
        esh = search_shards(ens, True)
        for m, rows in esh.items(): write(f'/search/en/{m}.json', json.dumps(rows, ensure_ascii=False, separators=(',', ':')))
        write('/search/en/index.json', json.dumps({'rub': [RUB_EN.get(r, r) for r in rub], 'months': [[m, len(esh[m])] for m in sorted(esh, reverse=True)]}, ensure_ascii=False, separators=(',', ':')))
        write('/en/search/', en_search_page(ens))
        write('/en/live.json', json.dumps({'losses': losses_box(True), 'latest': en_latest_box(ens)}, ensure_ascii=False))
    write('/en/rss.xml', en_rss(ens))
    for path, xml in sitemap_files(posts, days, ens, en_days).items(): write(path, xml)
    write('/404.html', page('Сторінку не знайдено | Maschtab', '<main><div class="wrap"><div class="article"><article class="body"><h1 style="font-family:var(--f-display);margin:22px 0 14px">Сторінку не знайдено</h1><p><a href="/">Перейти на головну →</a> · <a href="/arkhiv/">Архів</a> · <a href="/poshuk/">Пошук</a></p></article></div></div></main>', '', '/404.html'))
    tmp = mf + '.tmp'; json.dump(MAN, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':')); os.replace(tmp, mf)
    print(f'pages: {STATS["written"]} written, {STATS["skipped"]} unchanged, {len(posts)} news, {len(keys)} days, {time.time() - t0:.1f}s')



def main():
    pages = int(sys.argv[sys.argv.index('--pages') + 1]) if '--pages' in sys.argv else 5
    os.makedirs(DATA, exist_ok=True); os.makedirs(OUT, exist_ok=True)
    global LOSSES
    try: LOSSES = losses() if not OFFLINE else (json.load(open(os.path.join(DATA, 'losses.json'), encoding='utf-8')) if os.path.exists(os.path.join(DATA, 'losses.json')) else {})
    except Exception as ex: print('losses fail', ex)
    db_f = os.path.join(DATA, 'posts.json')
    db = {int(k): v for k, v in json.load(open(db_f, encoding='utf-8')).items()} if os.path.exists(db_f) else {}
    t_start = time.time()
    st = store_posts(); SUMS[:] = store_summaries()
    known = {k for k in db if k < 100000}  # номери постів TG; новини сховища мають номери від 100000
    new = fetch(pages, known) if not OFFLINE else []
    # пости TG, що вже є на сайті як новини сховища (ті самі новини з посиланням на сайт), не дублюємо
    st_tg = {p['tg'] for p in st if p.get('tg')}; st_titles = {p['title'].strip() for p in st}
    dup = {p['id'] for p in new if p['id'] in st_tg or p['title'].strip() in st_titles} | {k for k, v in db.items() if k < 100000 and (k in st_tg or v['title'].strip() in st_titles)}
    for p in new:
        if p['id'] in dup: continue
        old = db.get(p['id'], {}); p['kind'] = old.get('kind'); db[p['id']] = {**old, **p}
    for k in dup: db.pop(k, None)
    hidden = drop_hidden(db, st)  # після dup: пост прихованої новини в TG не має повернутися на сайт
    for p in st:
        if p['id'] in hidden: continue
        old = db.get(p['id'], {}); db[p['id']] = {**old, **p}
        if not OFFLINE: store_image(db[p['id']])
    rm = rubric_map()
    for p in db.values():
        p['rubric'] = rm.get(p['id']) or p.get('rubric') or guess(p)
        if p['rubric'] == 'Технології': p['rubric'] = 'Наука і технології'
        if p['rubric'] not in RUB: p['rubric'] = guess(p)
        if not p.get('kind') and not OFFLINE and not p.get('store'): save_image(p)
    try:
        if OFFLINE: raise ImportError('MASCHTAB_OFFLINE=1')
        import longform
        print('long from channel:', longform.from_channel(db))
        for p in db.values(): alt_image(p)
        longform.enrich(sorted(db.values(), key=lambda p: -p['ts']))
    except ImportError as ex: print('longform off:', ex)
    n = 0
    for p in sorted(db.values(), key=lambda p: -float(p['ts']))[:300]:
        if n >= 40: break
        if OFFLINE: break
        if p.get('kind') == 'photo' and not p.get('alt_done') and not p.get('orig_done'): orig_image(p); n += 1
    tmp = db_f + '.tmp'; json.dump({str(k): v for k, v in db.items()}, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False); os.replace(tmp, db_f)
    nosite = set()
    try:
        for line in open(os.path.join(PIPE, 'post_log.jsonl'), encoding='utf-8'):
            try: r = json.loads(line)
            except Exception: continue
            if r.get('nosite') and r.get('msg') and not r.get('chat'): nosite.add(int(r['msg']))
    except Exception: pass
    posts = sorted((p for p in db.values() if p['id'] not in nosite), key=lambda p: -p['ts'])  # Юрій 29.11: неофіційні джерела — лише Telegram
    if not posts: print('no posts'); return
    build_site(posts)
    print(f'ok: {len(new)} fetched, {len(st)} from store, {len(posts)} total, latest {posts[0]["id"]} {hm(posts[0]["ts"])}')
    return STORE and os.path.exists(STORE) and os.path.getmtime(STORE) > t_start  # поки збирали, двигун додав нову новину


if __name__ == '__main__':
    for _ in range(3):  # якщо під час збірки в сховищі з'явилась новина — одразу збираємо ще раз (не чекаючи таймера)
        if not main(): break
