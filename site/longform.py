"""Довга версія новини для сайту: повний текст джерела -> рерайт Claude (3–6 абзаців).

Telegram-канал лишається з короткою версією. Тут для кожного нового поста:
  1) читаємо пост джерела (t.me/<канал>/<id>) і статтю, на яку він посилається;
  2) сайти, що блокують ботів (403, Cloudflare-перевірка), НЕ обходимо — тоді працюємо з тим, що є;
  3) якщо матеріалу замало (< MIN_CHARS), лишаємо коротку версію;
  4) Claude пише рерайт лише з фактів джерела, без вигадок, з атрибуцією.
Env: ANTHROPIC_API_KEY, MASCHTAB_SITE_MODEL (за замовчуванням claude-haiku-5-5), MASCHTAB_LONG_PER_RUN (за замовчуванням 0 — вимкнено),
     MASCHTAB_SITE_DAILY_USD (окремий денний ліміт довгих версій), MASCHTAB_DAILY_USD (спільний ліміт з рушієм).
Облік: кожен виклик пишеться в data/usage_log.jsonl; рушій (engine/llm.py) враховує цей файл у своєму денному ліміті,
а тут перед кожним викликом перевіряємо і свій ліміт, і спільний (рушій + сайт).
"""
import os, re, html, json, datetime, urllib.request
from typing import List
from pydantic import BaseModel, Field

# Довгі версії зараз пише рушій (Haiku). Тут виклики моделі вмикаються лише явно через env, щоб випадково не писати Opus-ом
MODEL = os.environ.get('MASCHTAB_SITE_MODEL', 'claude-haiku-5-5')
PER_RUN = int(os.environ.get('MASCHTAB_LONG_PER_RUN', '0'))
MIN_CHARS = 350
SITE_LIMIT = float(os.environ.get('MASCHTAB_SITE_DAILY_USD', '1.5'))  # $ за добу (UTC) на довгі версії
TOTAL_LIMIT = float(os.environ.get('MASCHTAB_DAILY_USD', '6.5'))      # спільний ліміт рушій + сайт
SITE_USAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'usage_log.jsonl')
ENGINE_USAGE = os.path.join(os.environ.get('MASCHTAB_DIR', '/opt/maschtab'), 'usage_log.jsonl')
# $ за мільйон токенів (input, output); невідома модель (напр. серверний fallback) рахується за дорожчою ціною
PRICE = {'claude-opus-5-5': (4.0, 20.0), 'claude-sonnet-5-5': (2.0, 10.0), 'claude-haiku-5-5': (0.10, 0.50)}
PRICE_DEFAULT = (5.0, 25.0)
UA = 'Mozilla/5.0 (compatible; MaschtabSiteBuilder/1.0; +https://maschtab.com/pro-nas/)'
SKIP_HOSTS = ('suspilne.media', 'president.gov.ua', 'censor.net', 'espreso.tv', 'sud.ua', 'epravda.com.ua', 'mfa.gov.ua', 'dsns.gov.ua', 'mvs.gov.ua',  # 403 з сервера (перевірка 28.11)
              'youtube.com', 'youtu.be', 'x.com', 'twitter.com', 'facebook.com', 'instagram.com', 'tiktok.com')

RULES = """Ти журналіст українського новинного сайту Maschtab.com. Пишеш довгу версію новини для сайту на основі наданих матеріалів джерела.
Правила:
- Лише факти з наданих матеріалів. Нічого не вигадуй: жодних нових цифр, імен, цитат, дат чи оцінок. Якщо даних мало, пиши коротше, але не домислюй.
- Рерайт своїми словами українською, не копіюй речення джерела дослівно. Прямі цитати посадовців можна наводити в лапках, точно як у джерелі.
- Атрибуція: «як повідомив…», «за даними…» з назвою джерела.
- Нейтральний інформаційний стиль, без оцінок, емоцій і закликів. Російські війська — «російські війська», без лайки.
- lede: 1–2 речення, головне в новині. bullets: 2–3 короткі пункти «Коротко». paragraphs: 3–6 абзаців по 2–4 речення: подія, деталі, контекст (лише якщо він є в матеріалах), що далі.
- seo_description: 140–160 символів для Google, без лапок-ялинок на початку."""


class Long(BaseModel):
    lede: str
    bullets: List[str] = Field(description='2–3 пункти «Коротко»')
    paragraphs: List[str] = Field(description='3–6 абзаців')
    seo_description: str


def _get(url, limit=1_500_000):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Language': 'uk,en;q=0.8'})
    with urllib.request.urlopen(req, timeout=20) as r:
        if 'html' not in r.headers.get('Content-Type', 'text/html'): return ''
        return r.read(limit).decode('utf-8', 'replace')


def _text(h): return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', h))).strip()


def tg_post(link):
    """Текст поста-джерела в Telegram і посилання з нього."""
    m = re.match(r'https?://t\.me/(?:s/)?([\w_]+)/(\d+)', link or '')
    if not m: return '', []
    raw = _get(f'https://t.me/{m.group(1)}/{m.group(2)}?embed=1&mode=tme')
    mm = re.search(r'tgme_widget_message_text[^>]*>(.*?)</div>', raw, re.S)
    if not mm: return '', []
    body = mm.group(1)
    links = [html.unescape(u) for u in re.findall(r'href="(https?://[^"]+)"', body) if 't.me/' not in u]
    return _text(re.sub(r'<br\s*/?>', '\n', body)), links


def article(url, skip=True):
    """Основний текст статті: абзаци <p>. Захист від ботів не обходимо — просто повертаємо ''."""
    if not url or (skip and any(h in url for h in SKIP_HOSTS)): return ''
    try: raw = _get(url)
    except Exception: return ''
    if re.search(r'cf-challenge|Just a moment\.\.\.|captcha', raw[:5000], re.I): return ''
    raw = re.sub(r'<(script|style|nav|footer|header|aside|form)[^>]*>.*?</\1>', ' ', raw, flags=re.S | re.I)
    paras = [_text(p) for p in re.findall(r'<p[^>]*>(.*?)</p>', raw, re.S | re.I)]
    paras = [p for p in paras if len(p) > 60 and not re.search(r'cookie|підпис\w+ на|читайте також|реклама', p, re.I)]
    return '\n'.join(paras)[:12000]


def gather(p):
    parts = [f"Коротка версія (наш Telegram): {p['title']}. {p['body']}"]
    tg, links = ('', [])
    try: tg, links = tg_post(p.get('link'))
    except Exception: pass
    if tg: parts.append(f"Пост джерела ({p['src']}): {tg}")
    urls = links + ([p['link']] if p.get('link') and 't.me/' not in p['link'] else []) + [p.get('photo_link') or '']
    seen = set()
    for u in urls:
        if not u or u in seen or 't.me/' in u: continue
        seen.add(u)
        a = article(u)
        if len(a) > 300:
            parts.append(f"Стаття ({u}):\n{a}"); p['article_url'] = u; break
    src = '\n\n'.join(parts)
    return src if len(src) - len(parts[0]) >= MIN_CHARS else ''


def _spent(path, day):
    s = 0.0
    try:
        for l in open(path):
            try: r = json.loads(l)
            except ValueError: continue
            if r.get('at', '').startswith(day): s += r.get('usd', 0)
    except (FileNotFoundError, PermissionError): pass
    return s


def spent_today():
    """(витрати сайту, витрати рушія) за поточну добу UTC."""
    day = datetime.datetime.utcnow().strftime('%Y-%m-%d')
    return _spent(SITE_USAGE, day), _spent(ENGINE_USAGE, day)


def budget_left():
    site, engine = spent_today()
    return min(SITE_LIMIT - site, TOTAL_LIMIT - site - engine)


def _log_usage(model, usage, pid):
    i = (usage.input_tokens or 0) + (getattr(usage, 'cache_creation_input_tokens', 0) or 0) * 1.25
    cr = getattr(usage, 'cache_read_input_tokens', 0) or 0
    pin, pout = PRICE.get(model, PRICE_DEFAULT)
    usd = (i * pin + cr * pin * 0.1 + (usage.output_tokens or 0) * pout) / 1e6
    os.makedirs(os.path.dirname(SITE_USAGE), exist_ok=True)
    with open(SITE_USAGE, 'a') as f:
        f.write(json.dumps({'at': datetime.datetime.utcnow().isoformat(), 'model': model, 'tag': f'site_long:{pid}',
                            'in': usage.input_tokens, 'out': usage.output_tokens, 'usd': round(usd, 5)}) + '\n')
    return usd


_client = None


def write(p, src):
    global _client
    import anthropic
    _client = _client or anthropic.Anthropic()
    kw = dict(model=MODEL, max_tokens=16000, output_config={'effort': 'low'}, system=RULES, output_format=Long,
              messages=[{'role': 'user', 'content': f"Рубрика: {p['rubric']}. Заголовок: {p['title']}. Джерело: {p['src']}.\n\nМатеріали:\n{src}"}])
    if 'haiku' in MODEL:  # для Haiku серверних fallback немає
        r = _client.messages.parse(**kw)
    else:
        r = _client.beta.messages.parse(betas=['server-side-fallback-2026-07-01'], fallbacks='default', **kw)
    try: _log_usage(r.model, r.usage, p.get('id'))
    except OSError as ex: print('usage log fail:', ex)
    if r.stop_reason == 'refusal' or r.parsed_output is None: return None
    out = r.parsed_output.model_dump()
    if not (2 <= len(out['paragraphs']) <= 8): return None
    out['model'] = r.model
    u = r.usage; out['tokens'] = [u.input_tokens, u.output_tokens]
    return out


def enrich(posts, log=print):
    """Додає p['long'] найсвіжішим постам без довгої версії (не більше PER_RUN за запуск)."""
    if not os.environ.get('ANTHROPIC_API_KEY'): return 0
    done = 0
    import time
    for p in posts:
        if done >= PER_RUN: break
        if p['ts'] < time.time() - 36 * 3600: continue  # архів не переписуємо
        if p.get('long') or p.get('long_tried'): continue
        left = budget_left()
        if left <= 0:  # пост лишається з короткою версією; спробуємо в наступні запуски, коли почнеться нова доба
            site, engine = spent_today()
            log(f"long budget: сайт ${site:.2f}/{SITE_LIMIT}, разом ${site + engine:.2f}/{TOTAL_LIMIT} — пауза до нової доби UTC")
            break
        p['long_tried'] = True; done += 1
        try:
            src = gather(p)
            if not src: log(f"long skip {p['id']}: мало матеріалу"); continue
            res = write(p, src)
            if res: p['long'] = res; log(f"long ok {p['id']} {res['tokens']}")
            else: log(f"long none {p['id']}")
        except Exception as ex:
            p['long_tried'] = False if 'rate' in str(ex).lower() else True
            log(f"long fail {p['id']} {ex!r}")
    return done


LONG_CHANNEL = os.environ.get('MASCHTAB_LONG_CHANNEL', 'maschtab_site')  # публічний канал, куди хмарний Claude кладе довгі версії


def parse_long(text):
    """Повідомлення каналу довгих версій -> (id, dict). Формат: #p1336 / лід / Коротко: • … / абзаци / SEO: …"""
    lines = [l.strip() for l in text.replace('\r', '').split('\n')]
    m = re.match(r'#p(\d+)', lines[0] if lines else '')
    if not m: return None, None
    body = '\n'.join(lines[1:]).strip()
    seo = ''
    ms = re.search(r'\n?SEO:\s*(.+)\s*$', body)
    if ms: seo = ms.group(1).strip(); body = body[:ms.start()].strip()
    blocks = [b.strip() for b in re.split(r'\n\s*\n', body) if b.strip()]
    if not blocks: return None, None
    lede, bullets, paras = blocks[0], [], []
    for b in blocks[1:]:
        if b.lower().startswith('коротко'):
            bullets += [x.strip(' •-–').strip() for x in b.split('\n')[1:] if x.strip(' •-–').strip()]
        else: paras.append(re.sub(r'\s*\n\s*', ' ', b))
    if len(paras) < 2: return None, None
    return int(m.group(1)), {'lede': lede, 'bullets': bullets[:3], 'paragraphs': paras[:8], 'seo_description': seo or lede[:160], 'model': 'cloud'}


PHOTO_RE = re.compile(r'^\s*(?:#p(\d+)\s+)?Фото:\s*(https?://\S+)\s*(?:\|\s*([^|]+?))?\s*(?:\|\s*(https?://\S+))?\s*$')


def split_photos(text):
    """Рядки «Фото: URL | автор, ліцензія | сторінка файлу» (або «#p1350 Фото: …») -> {id: {...}}; повертає текст без них."""
    lines = text.split('\n'); first = re.match(r'\s*#p(\d+)', lines[0]) if lines else None
    keep, photos = [], {}
    for l in lines:
        m = PHOTO_RE.match(l)
        if not m: keep.append(l); continue
        pid = int(m.group(1) or (first.group(1) if first else 0))
        if pid: photos[pid] = {'url': m.group(2), 'by': (m.group(3) or 'Wikimedia Commons').strip()[:120], 'link': m.group(4) or m.group(2)}
    return '\n'.join(keep), photos


def parse_en(text):
    """Англійська версія: #en1336 / заголовок / лід / Key points: • … / абзаци / SEO: …"""
    lines = [l.strip() for l in text.replace('\r', '').split('\n')]
    m = re.match(r'#en(\d+)', lines[0] if lines else '')
    if not m: return None, None
    body = '\n'.join(lines[1:]).strip(); seo = ''
    ms = re.search(r'\n?SEO:\s*(.+)\s*$', body)
    if ms: seo = ms.group(1).strip(); body = body[:ms.start()].strip()
    blocks = [b.strip() for b in re.split(r'\n\s*\n', body) if b.strip()]
    if len(blocks) < 3: return None, None
    title, lede, bullets, paras = blocks[0].replace('\n', ' '), blocks[1].replace('\n', ' '), [], []
    for b in blocks[2:]:
        if b.lower().startswith('key points'):
            bullets += [x.strip(' •-–').strip() for x in b.split('\n')[1:] if x.strip(' •-–').strip()]
        else: paras.append(re.sub(r'\s*\n\s*', ' ', b))
    if not paras: return None, None
    return int(m.group(1)), {'title': title, 'lede': lede, 'bullets': bullets[:3], 'paragraphs': paras[:8], 'seo_description': seo or lede[:160]}


def from_channel(db, pages=3, log=print):
    """Підхоплює довгі версії з публічного каналу LONG_CHANNEL (t.me/s/...). Повертає кількість нових."""
    if not LONG_CHANNEL: return 0
    n, before = 0, None
    for _ in range(pages):
        try: raw = _get(f'https://t.me/s/{LONG_CHANNEL}' + (f'?before={before}' if before else ''))
        except Exception as ex: log(f'long channel fail {ex!r}'); break
        ids = [int(x) for x in re.findall(r'data-post="[^"/]+/(\d+)"', raw)]
        for body in re.findall(r'tgme_widget_message_text[^>]*>(.*?)</div>', raw, re.S):
            text = _text(re.sub(r'<br\s*/?>', ' \u23ce ', body)).replace('\u23ce', '\n')
            text, photos = split_photos(text)
            for pid, ph in photos.items():
                if pid in db and db[pid].get('alt_photo') != ph: db[pid]['alt_photo'] = ph; n += 1
            pid, long = parse_long(text)
            if pid in db and db[pid].get('long') != long: db[pid]['long'] = long; n += 1
            pid, en = parse_en(text)
            if pid in db and db[pid].get('en') != en: db[pid]['en'] = en; n += 1
        if not ids or min(ids) <= 1: break
        before = min(ids)
    return n
