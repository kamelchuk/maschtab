# MASCHTAB engine для сервера Hetzner (Claude API). Затверджено Юрієм 28.11.2026:
#   кожні 3 хв: збір джерел -> Haiku відбирає -> Sonnet пише короткий пост -> пост у @maschtabua
#   -> одразу Haiku пише довгу версію (і для частини новин EN) -> @maschtab_site (сайт забирає звідти).
# Запуск:
#   python3 engine.py run            # безкінечний цикл (systemd: maschtab-engine.service)
#   python3 engine.py once [--dry]   # один цикл; --dry нічого не публікує, лише друкує
#   python3 engine.py polls 14:05    # 4 пропозиції опитувань Юрію через Крістофера
#   python3 engine.py digest         # дайджест «Найважливіше» (08/14/20 за Києвом)
#   python3 engine.py cost           # витрати на API за сьогодні і за 30 днів
# Env (/etc/maschtab.env): MT_TOKEN, KR_TOKEN, KR_OWNER, ANTHROPIC_API_KEY, MASCHTAB_DIR,
#   MASCHTAB_PER_HOUR (20), MASCHTAB_NIGHT_PER_HOUR (10), MASCHTAB_DAILY_USD (6.5). EN — для кожної новини (Юрій 28.11)
import json, os, sys, re, time, html, datetime, zoneinfo, subprocess, urllib.request, traceback
from typing import List
from pydantic import BaseModel, Field

D = os.environ.get('MASCHTAB_DIR', os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, D)
import llm
KYIV = zoneinfo.ZoneInfo('Europe/Kyiv')
SEEN = os.path.join(D, 'seen_ids.json')
LOG = os.path.join(D, 'post_log.jsonl')
ELOG = os.path.join(D, 'engine.log')
PER_HOUR = int(os.environ.get('MASCHTAB_PER_HOUR', '20'))
NIGHT_PER_HOUR = int(os.environ.get('MASCHTAB_NIGHT_PER_HOUR', '10'))  # 00:00–07:00 за Києвом (економія ліміту $200/міс)
CYCLE_SEC = 180
MAX_PER_CYCLE = 6
DRY = '--dry' in sys.argv

def log(*a):
    line = datetime.datetime.now(KYIV).strftime('%d.%m %H:%M:%S ') + ' '.join(str(x) for x in a)
    print(line, flush=True)
    try: open(ELOG, 'a').write(line + '\n')
    except Exception: pass

# ---------- правила (короткі й стабільні, щоб працював кеш промптів) ----------
SELECT_RULES = """Ти випусковий редактор українського новинного Telegram-каналу @maschtabua (Масштаб). Канал працює цілодобово без ліміту на кількість: публікуй усі справді нові важливі новини, але кожну подію лише один раз.
З нових постів джерел обери найважливіші різні новини для публікації зараз.
Пріоритет: війна і безпека, офіційні рішення і заяви, Київ, економіка й енергетика, світ і політика, суспільство, наука і технології, спорт, життя.
Не обирай: рекламу, розіграші, збори коштів, анонси трансляцій і подкастів, «підпишіться», дрібні привітання, гороскопи, повтори тем, які вже є у списку опублікованих (повтор лише як важливий апдейт з новими фактами — тоді update=true).
Неофіційні канали (unofficial=true) — лише резонансні події, і лише якщо той самий факт є в офіційному чи редакційному джерелі серед поданих.
Повідомлення про вибухи без деталей («знову вибухи у Києві») не обирай — чекай офіційних даних про наслідки.
resonant=true — дуже резонансні чи чутливі новини (масові жертви, гучні звинувачення, скандали з посадовцями, неперевірене).
Якщо нічого вартого немає — поверни порожній список."""

WRITE_RULES = """Ти редактор українського новинного Telegram-каналу @maschtabua (Масштаб).
Зроби рерайт новини своїми словами українською: лише факти джерела, нейтрально, без оцінок, емоцій і вигадок. Російськомовне чи англомовне джерело — перекладай.
title: заголовок до 110 символів, без крапки в кінці, з головним фактом; якщо це заява — хто заявив.
body: 1–3 речення з ключовими деталями (хто, що, де, коли, цифри); атрибуція «повідомив/за даними» з назвою джерела.
rubric: одна з: Війна, Офіційно, Політика, Світ, Економіка, Енергетика, Київ, Суспільство, Життя, Спорт, Наука і технології.
tags: 2–3 хештеги українською через пробіл, перший — рубрика (#війна, #офіційно, #політика, #світ, #економіка, #енергетика, #Київ, #суспільство, #життя, #спорт, #наука).
short: 2–6 слів для текстової картки ВЕЛИКИМИ ЛІТЕРАМИ, цілими словами.
kw: 3–4 ключові слова українською для пошуку фото тієї ж новини в інших медіа.
wm: 2–3 запити англійською для Wikimedia Commons: людина з новини (ім'я латиницею), місто/місце, установа чи об'єкт. Не пиши абстракцій.
people: 0–2 ГОЛОВНІ дійові особи новини (хто діє, заявляє чи повідомляє), а не люди, згадані мимохідь (кумир героя, порівняння тощо) — точна назва їхньої статті в англійській Вікіпедії (напр. Volodymyr Zelenskyy, Giorgia Meloni, Oleksandr Usyk). Лише публічні особи з власною статтею; для приватних осіб — порожній список. ПЕРШИМ завжди той, хто заявляє чи повідомляє; якщо в нього немає статті у Вікіпедії, перший елемент — його ім'я англійською (напр. Maksym Bakhmatov), а згаданого (напр. Кличка) ставити лише другим.
people_uk: ті самі люди в тому ж порядку, але українською, як у тексті новини (ім'я та прізвище в називному відмінку, напр. Максим Бахматов). Включай і непублічних осіб, якщо саме вони заявляють чи є героями новини.
place: лише якщо сама подія сталася в конкретному місті чи місці (удар, аварія, відкриття тощо), а не просто згадка міста в інтерв'ю чи заяві; якщо новина про рішення органу влади без названої людини — назва статті англійської Вікіпедії про будівлю цього органу (напр. Government Building, Kyiv; Verkhovna Rada building); — назва статті в англійській Вікіпедії (напр. Los Angeles), інакше порожньо.
grave: true, якщо новина про удар, загибель, поранення, катастрофу чи інше горе; інакше false.
mood: 3–6 слів англійською для анонімного ілюстративного фото без облич, що передає суть (для новин про війну — лише українські військові, напр. 'Ukrainian soldiers trench', або конкретна зброя/уламки, напр. 'Shahed drone wreckage'; не іноземні військові) (напр. 'woman silhouette head down house', 'courtroom gavel', 'firefighters at night'). Без імен.
Російські війська — «російські війська», «росіяни», без лайки."""

LONG_RULES = """Ти журналіст українського новинного сайту Maschtab.com. Пишеш довгу версію новини на 1000–1200 знаків на основі матеріалів джерела.
- Лише факти з наданих матеріалів. Нічого не вигадуй: жодних нових цифр, імен, цитат, дат чи оцінок. Якщо даних замало для 3 абзаців — ok=false.
- Рерайт своїми словами українською, не копіюй речення дослівно. Прямі цитати можна наводити точно як у джерелі.
- Атрибуція: «як повідомив…», «за даними…» з назвою джерела. Нейтральний стиль.
- lede: 1–2 речення, головне. bullets: 2–3 короткі пункти «Коротко». paragraphs: рівно 3 абзаци по 2–3 речення: подія, деталі, контекст із матеріалів.
- seo: 140–160 символів для Google."""

EN_RULES = """You write the English version of a Ukrainian news story for maschtab.com/en. Every story published in Ukrainian must also appear in English (editor's rule), so always write it.
- Only facts from the provided material; never add numbers, names, quotes or context that are not there. If the material is thin, keep the text short rather than inventing anything.
- Target about 1000–1200 characters when the material allows; shorter is fine for thin material.
- Neutral wire-service style with attribution ("said", "according to"). Use "Russian forces", Ukrainian place names in Ukrainian transliteration (Kyiv, Kharkiv, Odesa).
- headline: up to 110 characters. lede: 1–2 sentences. points: 2–3 short bullet points. paragraphs: exactly 3 paragraphs (1–3 sentences each). seo: 140–160 characters."""

class Pick(BaseModel):
    id: str
    resonant: bool = False
    update: bool = False

class Picks(BaseModel):
    items: List[Pick]

class Post(BaseModel):
    rubric: str
    title: str
    body: str
    tags: str
    short: str
    kw: List[str]
    wm: List[str]
    people: List[str] = []
    people_uk: List[str] = []
    place: str = ''
    mood: str = ''
    grave: bool = False

class Long(BaseModel):
    ok: bool
    lede: str = ''
    bullets: List[str] = []
    paragraphs: List[str] = []
    seo: str = ''

class En(BaseModel):
    headline: str = ''
    lede: str = ''
    points: List[str] = []
    paragraphs: List[str] = []
    seo: str = ''

# ---------- допоміжне ----------
def recent(hours=24):
    since = (datetime.datetime.utcnow() - datetime.timedelta(hours=hours)).isoformat(); out = []
    try:
        for l in open(LOG):
            try: r = json.loads(l)
            except Exception: continue
            if r.get('ok') and r['at'] >= since: out.append(r)
    except FileNotFoundError: pass
    return out

def en_last_hour():
    since = time.time() - 3600; n = 0
    try:
        for l in open(os.path.join(D, 'engine_en.log')):
            if float(l.split()[0]) > since: n += 1
    except FileNotFoundError: pass
    return n

UA = {'User-Agent': 'Mozilla/5.0 (compatible; MaschtabNewsBot/1.0; +https://maschtab.com)', 'Accept-Language': 'uk,en;q=0.8'}
BLOCKED = ('facebook.com', 'instagram.com', 'x.com', 'twitter.com', 'youtube.com', 'youtu.be', 'whatsapp.com', 'viber.com', 'google.com', 'monobank', 'forms.gle', 'bit.ly', 'tiktok.com')
def article(url):
    """Текст статті за посиланням (best effort; сайти з антибот-захистом не обходимо)."""
    if not url or any(b in url for b in BLOCKED): return ''
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=15) as r:
            if 'html' not in r.headers.get('Content-Type', 'text/html'): return ''
            h = r.read(1_500_000).decode('utf-8', 'replace')
    except Exception: return ''
    ps = [re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', p))).strip() for p in re.findall(r'<p[^>]*>(.*?)</p>', h, re.S)]
    ps = [p for p in ps if len(p) > 60 and not re.search(r'cookie|підпис|subscribe|реклам|©', p, re.I)]
    return '\n'.join(ps)[:6000]

def collect():
    r = subprocess.run([sys.executable, os.path.join(D, 'collect.py'), '40'], capture_output=True, text=True, timeout=300)
    try: return json.loads(r.stdout)
    except Exception: log('collect error', r.stderr[-300:]); return []

def same_event(text, extra=()):
    """Юрій 29.11: та сама подія в іншому формулюванні — не публікувати. Haiku порівнює з опублікованим за 12 год. -> заголовок-дубль або None"""
    titles = [r['title'] for r in recent(12)][-120:] + list(extra)
    if not titles: return None
    q = ('Опубліковані заголовки:\n' + '\n'.join(f'{i}. {t}' for i, t in enumerate(titles, 1)) +
         f'\n\nНовий пост:\n{text[:600]}\n\nЧи повідомляє новий пост про ту саму подію, що й один з опублікованих, без суттєво нових фактів '
         '(нові загиблі/постраждалі, офіційне підтвердження, нове рішення — це суттєво нові факти)? '
         'Відповідай лише «ДУБЛЬ <номер>» або «НОВЕ».')
    try: a = llm.text(q, llm.HAIKU, max_tokens=50, tag='dup')
    except Exception as ex: log('dup check error', repr(ex)); return None
    m = re.search(r'ДУБЛЬ\s*(\d+)', a or '')
    if m and 1 <= int(m.group(1)) <= len(titles): return titles[int(m.group(1)) - 1]
    return None

# ---------- один цикл ----------
def cycle():
    import post, kristofer
    first = not os.path.exists(SEEN)
    seen = set(json.load(open(SEEN))) if not first else set()
    raw = [x for x in collect() if x['id'] not in seen and len(x.get('text', '')) > 40]
    if first:  # перший запуск: усе, що вже є в джерелах, вважаємо переглянутим (могло вийти до переїзду)
        json.dump(sorted({x['id'] for x in raw}), open(SEEN, 'w')); log(f'перший запуск: {len(raw)} постів позначено як переглянуті'); return 0
    if not raw: return 0
    seen |= {x['id'] for x in raw}
    json.dump(sorted(seen)[-8000:], open(SEEN, 'w'))
    done_hour = len(recent(1))
    cap = NIGHT_PER_HOUR if datetime.datetime.now(KYIV).hour < 7 else PER_HOUR
    room = min(MAX_PER_CYCLE, cap - done_hour)
    if room <= 0: log(f'ліміт {cap}/год досягнуто, пропускаю {len(raw)} нових'); return 0
    by_id = {x['id']: x for x in raw}
    titles = [r['title'] for r in recent(24)][-150:]
    brief = [{'id': x['id'], 'src': x['src'], 'unofficial': x.get('unofficial', False), 'photo': bool(x.get('img')), 'text': x['text'][:700]} for x in raw]
    prompt = ('Опубліковано за 24 год (не повторювати):\n' + '\n'.join('- ' + t for t in titles) +
              f'\n\nНові пости джерел:\n{json.dumps(brief, ensure_ascii=False)}\n\nОбери до {room} новин, найважливіші першими.')
    sel = llm.parse(llm.HAIKU, SELECT_RULES, prompt, Picks, tag='select')
    picks = [p for p in (sel.items if sel else []) if p.id in by_id][:room]
    log(f'нових {len(raw)}, обрано {len(picks)}')
    n = 0
    for i, pk in enumerate(picks):
        x = by_id[pk.id]
        try:
            if not pk.update:
                dup = same_event(x['text'], [by_id[q.id]['text'][:150] for q in picks[:i]])
                if dup: log('дубль події, пропускаю:', x['text'][:80].replace('\n', ' '), '~', dup[:80]); continue
            item = build(x, pk)
            if not item: continue
            if pk.resonant and x.get('unofficial'):  # Юрій 29.11: погодження лише для неофіційних джерел
                log('на погодження:', item['title'])
                if not DRY: kristofer.ask(item)
                continue
            if DRY: print(json.dumps(item, ensure_ascii=False, indent=1)); continue
            if n: time.sleep(45)
            r = post.publish(item)
            if r.get('ok'): n += 1
        except llm.BudgetExceeded as ex: log('СТОП:', ex); return n
        except Exception as ex: log('помилка', pk.id, repr(ex)); open(ELOG, 'a').write(traceback.format_exc())
    return n

def build(x, pk):
    t = datetime.datetime.fromisoformat(x['t'].replace('Z', '+00:00')).astimezone(KYIV)
    links = [html.unescape(l) for l in x.get('links', []) if not any(b in l for b in BLOCKED)][:2]
    art = article(links[0]) if links else ''
    src = f"Джерело: {x['src']} ({t:%d.%m.%Y %H:%M})\nПост:\n{x['text']}" + (f"\n\nСтаття ({links[0]}):\n{art}" if art else '')
    p = llm.parse(llm.SONNET, WRITE_RULES, src[:7000], Post, tag='write')
    if not p: return None
    item = {'id': x['id'], 'rubric': p.rubric, 'title': p.title, 'body': p.body, 'src': x['src'], 'link': 'https://t.me/' + x['id'],
            'links': links, 'when': t.strftime('%d.%m.%Y, %H:%M'), 'tags': p.tags, 'img': x.get('img'), 'kw': p.kw, 'wm': p.wm[:3], 'people': p.people[:2], 'people_uk': p.people_uk[:2], 'place': p.place, 'mood': p.mood, 'grave': p.grave, 'unofficial': bool(x.get('unofficial')),
            'short': p.short}
    if pk.update: item['update'] = True
    # Юрій 28.11: кожна українська новина виходить і англійською, 1:1, незалежно від кількості фактів
    for attempt in range(2):
        E = llm.parse(llm.HAIKU, EN_RULES, f"Ukrainian headline: {p.title}\nUkrainian text: {p.body}\n\n{src[:7000]}", En, tag='en')
        if E and E.headline and E.paragraphs:
            item['en'] = {'headline': E.headline, 'lede': E.lede, 'points': E.points[:3] or [E.lede], 'paragraphs': E.paragraphs[:4], 'seo': E.seo}; break
    if 'en' not in item: log('EN не вдалося:', p.title)
    material = x['text'] + ('\n' + art if art else '')
    if len(material) >= 500 and not pk.resonant:  # мало фактів — довгу версію не пишемо
        L = llm.parse(llm.HAIKU, LONG_RULES, f"Заголовок: {p.title}\nРубрика: {p.rubric}\n{src[:7000]}", Long, tag='long')
        if L and L.ok and 2 <= len(L.bullets) <= 3 and len(L.paragraphs) >= 3:
            item['long'] = {'lede': L.lede, 'bullets': L.bullets[:3], 'paragraphs': L.paragraphs[:6], 'seo': L.seo}
    return item

def run():
    log(f'engine старт: {PER_HOUR}/год (вночі {NIGHT_PER_HOUR}), EN для кожної новини, ліміт ${llm.DAILY_LIMIT}/добу')
    while True:
        t0 = time.time()
        try: cycle()
        except llm.BudgetExceeded as ex: log('СТОП до кінця доби (UTC):', ex); time.sleep(1800); continue
        except Exception as ex: log('цикл впав', repr(ex)); open(ELOG, 'a').write(traceback.format_exc())
        time.sleep(max(20, CYCLE_SEC - (time.time() - t0)))

# ---------- опитування, дайджест, витрати ----------
class Poll(BaseModel):
    q: str
    options: List[str]

class Polls(BaseModel):
    polls: List[Poll]

def polls(hhmm):
    import kristofer
    now = datetime.datetime.now(KYIV); h, m = map(int, hhmm.split(':'))
    at = now.replace(hour=h, minute=m, second=0, microsecond=0).astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')
    prompt = ('Головні теми, опубліковані за останні 12 год:\n' + '\n'.join('- ' + r['title'] for r in recent(12)) +
              '\n\nЗапропонуй 4 опитування для аудиторії каналу на найактуальніші теми: коротке нейтральне питання (до 250 символів) '
              'і 3–5 варіантів відповіді (до 90 символів кожен), без маніпуляцій і образ.')
    res = llm.parse(llm.SONNET, WRITE_RULES, prompt, Polls, tag='polls', effort='medium')
    batch = [p.model_dump() for p in (res.polls if res else [])[:4]]
    if batch: print(kristofer.ask_polls(batch, at, hhmm))

def polls8():
    """Юрій 28.11: щодня о 18:00 — 8 пропозицій, він обирає 4; виходять сьогодні 21:00, завтра 09:00, 15:00, 18:00."""
    import kristofer
    now = datetime.datetime.now(KYIV)
    def slot(days, h):
        t = (now + datetime.timedelta(days=days)).replace(hour=h, minute=0, second=0, microsecond=0)
        return [t.astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S'), ('сьогодні' if days == 0 else 'завтра') + f' {h:02d}:00']
    slots = [slot(0, 21), slot(1, 9), slot(1, 15), slot(1, 18)]
    prompt = ('Головні теми, опубліковані в каналі за останні 24 год:\n' + '\n'.join('- ' + r['title'] for r in recent(24)) +
              '\n\nЗапропонуй 8 різних опитувань для аудиторії каналу на найактуальніші теми дня — такі, які зараз обговорюють і про які '
              'опитують аудиторію провідні медіа. Кожне: коротке нейтральне питання (до 150 символів) і 3–5 варіантів відповіді '
              '(до 60 символів кожен), без маніпуляцій і образ. Теми не повторюються, найактуальніші першими.')
    res = llm.parse(llm.SONNET, WRITE_RULES, prompt, Polls, tag='polls', effort='medium')
    batch = [p.model_dump() for p in (res.polls if res else [])[:8]]
    for b in batch: b['q'] = b['q'][:290]; b['options'] = [o[:95] for o in b['options']][:10]
    if batch: print(kristofer.ask_polls8(batch, slots))

def digest():
    now = datetime.datetime.now(KYIV).replace(minute=0, second=0, microsecond=0)
    start = now - datetime.timedelta(hours=12 if now.hour < 12 else 6)
    u = lambda t: t.astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')
    subprocess.run([sys.executable, os.path.join(D, 'digest.py'), u(start), u(now), f'Найважливіше за {start:%H:%M}–{now:%H:%M}'], check=False)

def cost():
    day = datetime.datetime.utcnow().strftime('%Y-%m-%d'); month = (datetime.datetime.utcnow() - datetime.timedelta(days=30)).isoformat()
    t = {}; m = 0.0
    try:
        for l in open(llm.USAGE):
            r = json.loads(l)
            if r['at'] >= month: m += r['usd']
            if r['at'].startswith(day): t[r['tag']] = t.get(r['tag'], 0) + r['usd']
    except FileNotFoundError: pass
    print('Сьогодні (UTC):', {k: round(v, 2) for k, v in t.items()}, 'разом $%.2f' % sum(t.values()))
    print('За 30 днів: $%.2f' % m)

if __name__ == '__main__':
    mode = sys.argv[1] if len(sys.argv) > 1 else 'run'
    if mode == 'run': run()
    elif mode == 'once': print('опубліковано', cycle())
    elif mode == 'polls': polls(sys.argv[2])
    elif mode == 'polls8': polls8()
    elif mode == 'digest': digest()
    elif mode == 'cost': cost()
