# «В Масштаб»: forwarded posts to @kristoferiusbot -> rewrite (claude -p) -> card with source photo -> @maschtabua
import json, os, re, sys, subprocess, time, datetime, urllib.request, io, tempfile, threading
import post, uuid
DDIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'drafts'); os.makedirs(DDIR, exist_ok=True)
OWNER = os.environ.get('KR_OWNER', '375005180')
DRAFTS = os.path.join(DDIR, 'drafts.json')
from PIL import Image
RUBRICS = 'Війна, Офіційно, Політика, Економіка, Енергетика, Київ, Суспільство, Життя, Спорт, Наука і технології'
_wm = None; _lock = threading.Lock()
def is_cmd(t):
    t = (t or '').lower().replace('ё', 'е')
    return len(t) < 60 and bool(re.search(r'ма(ш|с)?(т|ч)?та?б|maschtab|mashtab|масштаб', t))
def tg_file(K, fid):
    r = json.load(urllib.request.urlopen(f'https://api.telegram.org/bot{K}/getFile?file_id={fid}', timeout=30))
    return f"https://api.telegram.org/file/bot{K}/{r['result']['file_path']}"
def transcribe(K, fid):
    raw = urllib.request.urlopen(tg_file(K, fid), timeout=60).read()
    with tempfile.NamedTemporaryFile(suffix='.ogg', dir='/tmp') as f:
        f.write(raw); f.flush()
        r = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'stt.py'), f.name], capture_output=True, text=True, timeout=180, cwd='/tmp')
    if r.returncode: raise RuntimeError((r.stderr or '')[-200:])
    return r.stdout.strip()
def origin(m):
    o = m.get('forward_origin') or {}
    ch = o.get('chat') or o.get('sender_chat') or {}
    name = ch.get('title') or (o.get('sender_user') or {}).get('first_name') or o.get('sender_user_name') or 'Telegram'
    un = ch.get('username'); mid = o.get('message_id')
    link = f'https://t.me/{un}/{mid}' if un and mid else (f'https://t.me/{un}' if un else '')
    ts = o.get('date') or m.get('date')
    return name, un, link, ts
class _R:  # відповідь у формі subprocess-результату (для логів нижче)
    def __init__(self, out, err='', rc=0): self.stdout, self.stderr, self.returncode = out, err, rc
def _ask(prompt):
    import llm  # Claude API на сервері, `claude -p` у хмарі
    try: return _R(llm.text(prompt, llm.SONNET, tag='vmaschtab'))
    except Exception as ex: return _R('', repr(ex), 1)
def rewrite(text, src):
    prompt = ("Ти редактор українського новинного Telegram-каналу «Масштаб». Зроби рерайт новини нижче українською мовою: "
              "своїми словами (не копіюй речення джерела), нейтрально, фактично, без оцінок, без емодзі, без закликів підписатися та реклами каналу-джерела; не додавай фактів, яких немає в тексті. "
              "Поверни ЛИШЕ JSON без пояснень: {\"title\": заголовок до 110 символів, \"body\": рерайт 1–3 речення до 500 символів, "
              f"\"rubric\": одна з [{RUBRICS}], \"tags\": два хештеги через пробіл (перший — рубрика малими літерами), "
              "\"short\": коротка версія заголовка ВЕЛИКИМИ літерами до 45 символів, лише цілі слова}.\n\n"
              f"Джерело: {src}\nТекст:\n{text}")
    for attempt in range(3):
        r = _ask(prompt + ('\n\nВідповідь — тільки JSON-об\'єкт.' if attempt else ''))
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'vmaschtab.log'), 'a') as f:
            f.write(json.dumps({'t': time.time(), 'rc': r.returncode, 'out': r.stdout[-1500:], 'err': r.stderr[-500:], 'text': text[:300]}, ensure_ascii=False) + '\n')
        mt = re.search(r'\{.*\}', r.stdout, re.S)
        if mt:
            try:
                d = json.loads(mt.group(0))
                if d.get('title') and d.get('body'): return d
            except Exception: pass
    raise RuntimeError('рерайт не вдався: ' + (r.stdout or r.stderr)[-150:])
def process(K, items, notify):
    groups = {}
    for m in items: groups.setdefault(m.get('media_group_id') or m['message_id'], []).append(m)
    for g in groups.values():
        try:
            text = next((x.get('text') or x.get('caption') for x in g if x.get('text') or x.get('caption')), '')
            if not text: notify('⚠️ У пересланому повідомленні немає тексту — нема з чого робити рерайт.'); continue
            name, un, link, ts = origin(g[0])
            r = rewrite(text, name)
            when = (datetime.datetime.utcfromtimestamp(ts) + datetime.timedelta(hours=2)).strftime('%d.%m.%Y, %H:%M')
            p = {'id': f"{un or 'fwd'}/{g[0].get('forward_origin', {}).get('message_id', g[0]['message_id'])}", 'rubric': r.get('rubric'), 'title': r['title'], 'body': r['body'],
                 'src': name, 'link': link or 'https://t.me/maschtabua', 'when': when, 'tags': r.get('tags', ''), 'short': r.get('short') or r['title'].upper()[:45], 'kw': ''}
            ph = next((x['photo'][-1] for x in g if x.get('photo')), None)
            vd = next((x.get('video') or x.get('animation') for x in g if x.get('video') or x.get('animation')), None)
            photos = [x['photo'][-1]['file_id'] for x in g if x.get('photo')]
            if ph: p['img'] = tg_file(K, ph['file_id']); p['_fid'] = ph['file_id']
            elif vd:
                try:
                    fr = post.video_frame(tg_file(K, vd['file_id']))
                    if fr is not None:
                        loc = os.path.join(DDIR, uuid.uuid4().hex[:8] + '.jpg'); fr.convert('RGB').save(loc, quality=92); p['_local'] = loc; p['img'] = 'video'
                except Exception as ex: open(post.LOG + '.err', 'a').write(f'vm video {ex!r}\n')
                if not p.get('_local') and vd.get('thumbnail'): p['img'] = tg_file(K, vd['thumbnail']['file_id'])
            if p.get('img'): p['photoUrl'] = link or 'https://t.me/maschtabua'; p['photoBy'] = name
            else: p['kw'] = ' '.join(r['title'].split()[:4])
            p['_photos'] = photos; p['_pi'] = 0; p['_text'] = text
            preview(K, p, notify)
        except Exception as ex:
            open(post.LOG + '.err', 'a').write(f'vmaschtab {ex!r}\n'); notify('⚠️ Помилка обробки «В Масштаб»: ' + str(ex)[:200])

def dload(): return json.load(open(DRAFTS)) if os.path.exists(DRAFTS) else {}
def dsave(d): json.dump({k: {**v, 'img': ('tgfile' if 'api.telegram.org' in str(v.get('img')) else v.get('img'))} for k, v in d.items()}, open(DRAFTS, 'w'), ensure_ascii=False)
def kapi(K, m, body):
    try: return json.load(urllib.request.urlopen(urllib.request.Request(f'https://api.telegram.org/bot{K}/{m}', data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'}), timeout=40))
    except Exception as e: return {'ok': False, 'description': str(e)}
def pub_fields(p): return {k: v for k, v in p.items() if not k.startswith('_') or k == '_local'}
def preview(K, p, notify, key=None):
    key = key or uuid.uuid4().hex[:8]
    kb = json.dumps({'inline_keyboard': [[{'text': '✅ Публікувати', 'callback_data': f'v:pub:{key}'}], [{'text': '🔄 Інший текст', 'callback_data': f'v:txt:{key}'}, {'text': '🖼 Інше фото', 'callback_data': f'v:img:{key}'}]]})
    if p.get('_fid'): p['img'] = tg_file(K, p['_fid'])
    r = post.send(pub_fields(p), chat=OWNER, extra={'prefix': '👀 Перегляд «В Масштаб». Відповідайте на це повідомлення текстом чи голосом, щоб змінити, або фото, щоб замінити фото.\n\n', 'reply_markup': kb, '_token': K})
    if not r.get('ok'): notify('⚠️ Не вдалося показати перегляд: ' + str(r.get('description'))); return
    d = dload(); old = d.get(key, {}).get('_mid')
    if old: kapi(K, 'editMessageReplyMarkup', {'chat_id': OWNER, 'message_id': old, 'reply_markup': {'inline_keyboard': []}})
    p['_mid'] = r['result']['message_id']; d[key] = p; dsave(d)
def by_mid(mid):
    for k, v in dload().items():
        if v.get('_mid') == mid: return k
def edit(K, key, instr, notify, alt=False):
    d = dload(); p = d.get(key)
    if not p: notify('Цей перегляд уже закрито.'); return
    prompt = ("Ти редактор українського новинного Telegram-каналу «Масштаб». Ось чернетка поста і оригінальний текст джерела. "
              + ("Запропонуй інший варіант заголовка і рерайту своїми словами." if alt else f"Внеси правку редактора: «{instr}».")
              + " Не додавай фактів, яких немає в оригіналі. Поверни ЛИШЕ JSON {\"title\", \"body\", \"short\" (ВЕЛИКИМИ, до 45 символів, цілі слова)}.\n\n"
              + json.dumps({'title': p['title'], 'body': p['body'], 'short': p.get('short')}, ensure_ascii=False) + "\n\nОригінал:\n" + p.get('_text', ''))
    r = _ask(prompt)
    mt = re.search(r'\{.*\}', r.stdout, re.S)
    try: nd = json.loads(mt.group(0))
    except Exception: notify('⚠️ Не вдалося внести правку, спробуйте сформулювати інакше.'); return
    for k in ('title', 'body', 'short'):
        if nd.get(k): p[k] = nd[k]
    preview(K, p, notify, key)
def set_photo(K, key, fid, notify, own=True):
    d = dload(); p = d.get(key)
    if not p: notify('Цей перегляд уже закрито.'); return
    p['img'] = tg_file(K, fid); p['_fid'] = fid; p.pop('_local', None)
    if own: p['photoUrl'] = 'https://t.me/maschtabua'; p['photoBy'] = 'Масштаб'
    preview(K, p, notify, key)
def button(K, act, key, notify):
    d = dload(); p = d.get(key)
    if not p: notify('Цей перегляд уже закрито.'); return
    if act == 'pub':
        d.pop(key); dsave(d)
        if p.get('_fid'): p['img'] = tg_file(K, p['_fid'])
        res = post.send(pub_fields({k: v for k, v in p.items() if k != '_mid'}), extra={'prefix': ''})
        note = f"✅ Опубліковано: t.me/maschtabua/{res['result']['message_id']}" if res.get('ok') else '⚠️ Не вдалося: ' + str(res.get('description'))
        kapi(K, 'editMessageReplyMarkup', {'chat_id': OWNER, 'message_id': p['_mid'], 'reply_markup': {'inline_keyboard': [[{'text': note[:60], 'callback_data': 'done'}]]}})
        notify(note + '\n' + p['title'])
    elif act == 'txt': edit(K, key, '', notify, alt=True)
    elif act == 'img':
        ph = p.get('_photos') or []
        if len(ph) > 1:
            p['_pi'] = (p.get('_pi', 0) + 1) % len(ph); d[key] = p; dsave(d); set_photo(K, key, ph[p['_pi']], notify, own=False)
        else: notify('Інших фото в пості немає. Надішліть своє фото у відповідь на перегляд, і я поставлю його на картку.')
