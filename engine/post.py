# Container-side fallback poster for @maschtabua. Usage: python3 post.py queue.json GAP_MIN
import urllib.parse, json, sys, time, io, html, urllib.request, uuid, os, datetime, re
from PIL import Image, ImageDraw, ImageFont, ImageFilter
TOKEN = os.environ['MT_TOKEN']; CH = '@maschtabua'
B = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
LOG = os.path.join(os.environ.get('MASCHTAB_DIR', '/mnt/project-files/maschtab-telegram-test'), 'post_log.jsonl')
def font(s): return ImageFont.truetype(B, s)
def wrap(d, text, f, maxw):
    lines, cur = [], ''
    for w in text.split():
        t = (cur + ' ' + w).strip()
        if d.textlength(t, font=f) > maxw and cur: lines.append(cur); cur = w
        else: cur = t
    if cur: lines.append(cur)
    return lines
def render(p):
    # no photo anywhere: whole card = big UPPERCASE headline (p['short'] if given), "- Maschtab.com -" label like on photo cards
    W, H = 1280, 1024
    g = Image.new('RGB', (W, H)); gd = ImageDraw.Draw(g)
    for y in range(H):
        t = y / H; gd.line([(0, y), (W, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip((30, 79, 214), (13, 18, 28))))
    ov = Image.new('RGBA', (W, H), (0, 0, 0, 0)); od = ImageDraw.Draw(ov); h = abs(hash(p['title']))
    for i in range(5):
        r = 150 + (h >> (i * 4)) % 260; x = (h >> (i * 5)) % W; y = (h >> (i * 6)) % H
        od.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, 18))
    im = Image.alpha_composite(g.convert('RGBA'), ov.filter(ImageFilter.GaussianBlur(40))).convert('RGB'); d = ImageDraw.Draw(im)
    text = (p.get('short') or p['title']).upper()
    # a short that is just the title cut mid-word (old [:40] default) -> use the full title and fit it
    if p.get('short') and p['title'].upper().startswith(text) and len(p['title']) > len(text): text = p['title'].upper()
    top, bottom = 90, H - 190; fs = 150; maxw = W - 140
    while True:
        f = font(fs); lines = wrap(d, text, f, maxw)
        fits = len(lines) * fs * 1.12 <= bottom - top and all(d.textlength(l, font=f) <= maxw for l in lines)
        if fits: break
        if fs <= 40:
            # still too long at minimum size: drop trailing words until it fits, end with an ellipsis
            words = text.split()
            while len(words) > 1:
                words.pop(); cand = ' '.join(words).rstrip(':,;.—-') + '…'
                lines = wrap(d, cand, f, maxw)
                if len(lines) * fs * 1.12 <= bottom - top and all(d.textlength(l, font=f) <= maxw for l in lines): break
            break
        fs -= 4
    lh = fs * 1.12; y0 = top + (bottom - top - len(lines) * lh) / 2
    for i, l in enumerate(lines): d.text((70, y0 + i * lh), l, font=f, fill='white')
    lab = '- Maschtab.com -'; lf = font(44); lw = d.textlength(lab, font=lf)
    d.text((70, H - 130), lab, font=lf, fill='white'); d.rectangle([70, H - 70, 70 + lw, H - 62], fill='#F2B705')
    buf = io.BytesIO(); im.save(buf, 'JPEG', quality=90); return buf.getvalue()
def caption(p):
    e = html.escape
    ph = f". Фото: <a href=\"{p.get('photoUrl') or 'https://t.me/' + (p.get('img_id') or p['id'])}\">{e(p.get('photoBy') or p['src'])}</a>" if p.get('img') and p.get('id') else ''
    c = f"<b>{e(p['title'])}</b>\n\n{e(p['body'])}\n\n<i>Джерело: <a href=\"{p['link']}\">{e(p['src'])}</a>, {p['when']}{ph}</i>"
    if p.get('site_url'): c += f"\n\n<a href=\"{p['site_url']}\">Читати на Maschtab.com →</a>"  # Юрій 09.12: у кожному пості — посилання на сайт
    return c + ('\n\n' + p['tags'] if p.get('tags') else '')
RSS = {'pravda.com.ua': 'https://www.pravda.com.ua/rss/', 'censor.net': 'https://assets.censor.net/rss/censor.net/rss_uk_news.xml'}
def rss_photo(u):
    # sites that block bots on pages but publish official RSS: take the <enclosure> image of the matching item
    import re
    feed = next((f for d, f in RSS.items() if d in u), None)
    if not feed: return None
    try: x = urllib.request.urlopen(urllib.request.Request(feed, headers={'User-Agent': 'Mozilla/5.0'}), timeout=20).read().decode('utf-8', 'ignore')
    except Exception: return None
    key = u.rstrip('/').split('/')[-1]
    for it in x.split('<item>')[1:]:
        if key and key in it:
            m = re.search(r'<enclosure url="([^"]+)"', it)
            return m.group(1) if m else None
def article_photo(p):
    for u in [p.get('link')] + list(p.get('links') or []):
        r = rss_photo(u or '')
        if r: p['img'] = r; p['photoUrl'] = u; return True
    # Telegram post without photo: take the lead photo from the linked article (twitter:image / og:image, skipping auto-generated cards)
    import re
    for u in [p.get('link')] + list(p.get('links') or []):
        if not u or 't.me/' in u: continue
        try: h = urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36'}), timeout=20).read().decode('utf-8', 'ignore')
        except Exception as ex: open(LOG + '.err', 'a').write(f"article {u} {ex!r}\n"); continue
        for key in ('twitter:image', 'og:image'):
            m = re.search(r'<meta[^>]+(?:property|name)="' + key + r'"[^>]+content="([^"]+)"', h) or re.search(r'<meta[^>]+content="([^"]+)"[^>]+(?:property|name)="' + key + '"', h)
            if m and 'generated' not in m.group(1) and not any(b in m.group(1).lower() for b in ('logo', 'social', 'default', 'placeholder')):
                p['img'] = html.unescape(m.group(1)); p['photoUrl'] = u; return True
def kwlist(p):
    # keywords -> list of word stems (kw may be a list or a space-separated string; a bare string used to be split into letters and matched anything)
    import re
    kw = p.get('kw') or []
    if isinstance(kw, str): kw = kw.split()
    out = []
    for k in kw:
        for w in re.findall(r"[\w’'-]+", str(k).lower()):
            if len(w) >= 3: out.append(w if len(w) <= 5 else w[:max(5, len(w) - 2)])
    return list(dict.fromkeys(out))
def kw_ok(sc, kw): return len(kw) >= 2 and sc >= max(2, -(-len(kw) * 2 // 3))
FEEDS = {'УНІАН': 'https://rss.unian.net/site/news_ukr.rss', 'РБК-Україна': 'https://www.rbc.ua/static/rss/all.ukr.rss.xml', 'Цензор.НЕТ': 'https://assets.censor.net/rss/censor.net/rss_uk_news.xml'}
def feed_photo(p, kw):
    # same story with a photo in other sites' official RSS (by keywords)
    import re
    best = (0, None)
    for name, f in FEEDS.items():
        try: x = urllib.request.urlopen(urllib.request.Request(f, headers={'User-Agent': 'Mozilla/5.0'}), timeout=20).read().decode('utf-8', 'ignore')
        except Exception: continue
        for it in x.split('<item>')[1:150]:
            t = (re.search(r'<title>(.*?)</title>', it, re.S) or [None, ''])[1].lower()
            sc = sum(k in t for k in kw); m = re.search(r'<enclosure url="([^"]+)"', it); l = re.search(r'<link>(.*?)</link>', it)
            if m and l and sc > best[0]: best = (sc, (m.group(1), l.group(1).strip(), name))
    if best[1] and kw_ok(best[0], kw):
        p['img'], p['photoUrl'], p['photoBy'] = best[1]; return True
def commons_photo(p):
    # last resort before the blue card (Юрій 28.11: too many text cards): openly licensed Commons photo of the person/place/institution.
    # p['wm'] = search phrase or list of phrases (English works best); each candidate is vision-checked against the news before use.
    import urllib.parse, re
    qs = p.get('wm') or []
    if isinstance(qs, str): qs = [qs]
    if not qs: return
    bad = re.compile(r'map|flag|coat.of.arms|logo|locator|svg|герб|прапор|карта|логотип', re.I)
    seen = recent_hashes(); tried = 0
    for q in qs[:3]:
        api = 'https://commons.wikimedia.org/w/api.php?' + urllib.parse.urlencode({'action': 'query', 'format': 'json', 'generator': 'search', 'gsrsearch': q + ' filetype:bitmap', 'gsrnamespace': 6, 'gsrlimit': 8, 'prop': 'imageinfo', 'iiprop': 'url|extmetadata|size', 'iiurlwidth': 1280})
        d = None
        for i in range(4):
            try: d = json.load(urllib.request.urlopen(urllib.request.Request(api, headers={'User-Agent': 'MaschtabNewsBot/1.0 (https://maschtab.com; news site) python-urllib/3'}), timeout=20)); break
            except Exception as ex:
                open(LOG + '.err', 'a').write(f"commons {q} {ex!r}\n")
                if '429' not in repr(ex): break
                time.sleep(15 * (i + 1))
        if d is None: continue
        pages = sorted((d.get('query') or {}).get('pages', {}).values(), key=lambda x: x.get('index', 99))
        for pg in pages[:5]:
            ii = (pg.get('imageinfo') or [{}])[0]; md = ii.get('extmetadata') or {}
            lic = (md.get('LicenseShortName') or {}).get('value', '')
            if ii.get('width', 0) < 800 or not re.search(r'CC|Public domain|PD', lic, re.I) or bad.search(pg.get('title', '')): continue
            u = re.sub(r'\?.*$', '', (ii.get('thumburl') or ii['url']).replace('//thumb.wikimedia.org/', '//upload.wikimedia.org/'))
            try:
                raw = urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'MaschtabNewsBot/1.0 (https://maschtab.com; news site) python-urllib/3'}), timeout=40).read()
                im = Image.open(io.BytesIO(raw)).convert('RGB')
            except Exception: continue
            if dist_min(dhash(im), seen) <= 12: continue  # Юрій 28.11: neighbouring posts must not look alike
            buf = io.BytesIO(); im.save(buf, 'JPEG', quality=85); tried += 1
            if not photo_matches(dict(p, body=p.get('body', '') + ' (candidate photo file: ' + pg.get('title', '') + ')'), buf.getvalue()): 
                if tried >= 4: return
                continue
            artist = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', (md.get('Artist') or {}).get('value', ''))).strip()[:60] or 'Wikimedia Commons'
            p['_pil'] = im; p['img'] = u; p['photoUrl'] = ii.get('descriptionurl'); p['photoBy'] = f"{artist} / Wikimedia Commons, {lic}"; p['_nocheck'] = True
            open(LOG + '.err', 'a').write(f"commons ok {p.get('id')} {pg.get('title','')[:60]}\n")
            return True
UA = {'User-Agent': 'MaschtabNewsBot/1.0 (https://maschtab.com; news site) python-urllib/3'}
def _jget(u):
    return json.load(urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=20))
def _wiki_lead(title):
    """Головне фото статті англійської Вікіпедії + перевірка вільної ліцензії на Commons. -> (PIL, url, credit, lic) або None"""
    import urllib.parse, re
    d = _jget('https://en.wikipedia.org/w/api.php?' + urllib.parse.urlencode({'action': 'query', 'format': 'json', 'redirects': 1, 'titles': title, 'prop': 'pageimages', 'piprop': 'name'}))
    pg = next(iter((d.get('query') or {}).get('pages', {}).values()), {})
    name = pg.get('pageimage')
    if not name or re.search(r'map|flag|coat.of.arms|logo|locator|\.svg|signature|seal', name, re.I): return None
    c = _jget('https://commons.wikimedia.org/w/api.php?' + urllib.parse.urlencode({'action': 'query', 'format': 'json', 'titles': 'File:' + name, 'prop': 'imageinfo', 'iiprop': 'url|extmetadata|size', 'iiurlwidth': 1280}))
    cp = next(iter((c.get('query') or {}).get('pages', {}).values()), {})
    ii = (cp.get('imageinfo') or [{}])[0]; md = ii.get('extmetadata') or {}
    lic = (md.get('LicenseShortName') or {}).get('value', '')
    if not ii or not re.search(r'CC|Public domain|PD', lic, re.I) or ii.get('width', 0) < 400: return None
    u = ii.get('thumburl') or ii['url']
    im = Image.open(io.BytesIO(urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40).read())).convert('RGB')
    artist = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', (md.get('Artist') or {}).get('value', ''))).strip()[:40] or 'Wikimedia Commons'
    return im, ii.get('descriptionurl'), artist, lic
_FB = {}
def face_box(im):
    """Юрій 29.11: не обрізати обличчя. Рамка всіх облич (частки ширини/висоти) або None. Haiku, мініатюра 512px."""
    import llm
    try: key = dhash(im)
    except Exception: key = None
    if key in _FB: return _FB[key]
    t = im.convert('RGB').copy(); t.thumbnail((512, 512)); b = io.BytesIO(); t.save(b, 'JPEG', quality=80)
    fb = None
    try:
        a = llm.vision("Find all clearly visible human faces in this image. If there are none, reply NONE. Otherwise reply with exactly four numbers "
                       "between 0 and 1: left top right bottom of ONE box that encloses all those faces including hair and chin, as fractions of the "
                       "image width and height. Numbers only, separated by spaces.", b.getvalue(), tag='face')
        n = re.findall(r'\d*\.\d+|\d+', a or '')
        if 'NONE' not in (a or '').upper() and len(n) >= 4:
            x1, y1, x2, y2 = [min(1.0, max(0.0, float(v))) for v in n[:4]]
            if x2 > x1 and y2 > y1: fb = (x1, y1, x2, y2)
    except Exception as ex: open(LOG + '.err', 'a').write(f"facebox {ex!r}\n")
    if key is not None: _FB[key] = fb
    return fb
def crop_cover(im, W, H, fb=None):
    """Заповнити кадр W x H; якщо є обличчя — вікно так, щоб обличчя було повністю в кадрі із запасом над головою."""
    s = max(W / im.width, H / im.height); r = im.convert('RGB').resize((int(im.width * s) + 1, int(im.height * s) + 1), Image.LANCZOS)
    if fb:
        fx1, fy1, fx2, fy2 = fb[0] * r.width, fb[1] * r.height, fb[2] * r.width, fb[3] * r.height
        fh = fy2 - fy1
        x = int(min(max(0, (fx1 + fx2) / 2 - W / 2), r.width - W))
        y = int(min(max(0, fy1 - 0.45 * fh), r.height - H))
    else:
        x = (r.width - W) // 2; y = (r.height - H) // 2
    return r.crop((x, y, x + W, y + H))
def _commons_candidates(q, n=8, minw=800):
    import urllib.parse
    try: d = _jget('https://commons.wikimedia.org/w/api.php?' + urllib.parse.urlencode({'action': 'query', 'format': 'json', 'generator': 'search', 'gsrsearch': q + ' filetype:bitmap', 'gsrnamespace': 6, 'gsrlimit': n, 'prop': 'imageinfo', 'iiprop': 'url|extmetadata|size', 'iiurlwidth': 1280}))
    except Exception as ex: open(LOG + '.err', 'a').write(f"commonsq {q} {ex!r}\n"); return []
    out = []
    for pg in sorted((d.get('query') or {}).get('pages', {}).values(), key=lambda x: x.get('index', 99)):
        ii = (pg.get('imageinfo') or [{}])[0]; md = ii.get('extmetadata') or {}
        lic = (md.get('LicenseShortName') or {}).get('value', '')
        if ii.get('width', 0) < minw or not re.search(r'CC|Public domain|PD', lic, re.I) or re.search(r'map|flag|logo|svg|coat.of.arms|signature', pg.get('title', ''), re.I): continue
        artist = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', (md.get('Artist') or {}).get('value', ''))).strip()[:40] or 'Wikimedia Commons'
        out.append((ii.get('thumburl') or ii['url'], ii.get('descriptionurl'), artist, lic))
    return out
def _person(name, grave):
    """Фото людини: головне фото статті Вікіпедії, далі інші фото з Commons. Не схоже на нещодавні, обличчя ціле,
    для трагічних новин — без усмішки. -> (PIL, url, credit, lic) або None"""
    import llm
    cands = []
    try:
        r = _wiki_lead(name)
        if r: cands.append(r)
    except Exception as ex: open(LOG + '.err', 'a').write(f"wikiperson {name} {ex!r}\n")
    seen = recent_hashes(); tried = 0
    def more():
        if not cands: return  # Юрій 29.11: без статті у Вікіпедії — ризик однофамільця, не шукаємо
        for u, du, a, lic in _commons_candidates(f'"{name}"', 10):
            try: yield Image.open(io.BytesIO(urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40).read())).convert('RGB'), du, a, lic
            except Exception: continue
    import itertools
    for im, du, a, lic in itertools.chain(cands, more()):
        if dist_min(dhash(im), seen) <= 12: continue
        tried += 1
        t = im.copy(); t.thumbnail((768, 768)); b = io.BytesIO(); t.save(b, 'JPEG', quality=85)
        q = (f"Is this a clear photo of {name}, where one main person's whole face is visible and not cut off by the image edge"
             + (", with a serious or neutral expression (NOT smiling or laughing)" if grave else "")
             + "? Reply with one word: YES or NO.")
        try: ok = llm.vision(q, b.getvalue(), tag='person').upper().startswith('YES')
        except Exception: ok = True
        open(LOG + '.err', 'a').write(f"personcheck {'YES' if ok else 'NO'} {name} {du}\n")
        if ok: return im, du, a, lic
        if tried >= 5: break
    return None
def _half(im, W, H):
    # портрет у половину кадру: заповнити за висотою, обличчя зазвичай у верхній третині по центру
    return crop_cover(im, W, H, face_box(im))
def _collage(a, b):
    W, H = 1280, 1024; im = Image.new('RGB', (W, H), 'black')
    im.paste(_half(a, W // 2 - 3, H), (0, 0)); im.paste(_half(b, W // 2 - 3, H), (W // 2 + 3, 0)); return im
def people_photo(p):
    """Юрій 28–29.11: фото головних людей новини (двоє — колаж); різні кадри, обличчя цілі, у трагічних новинах без усмішок."""
    names = [n for n in (p.get('people') or []) if n][:2]
    got = [_person(n, p.get('grave')) for n in names]
    if not got or not got[0]:  # Юрій 29.11: немає фото того, хто заявляє, — не ставимо лише згаданого (Кличко замість Бахматова)
        if names: open(LOG + '.err', 'a').write(f"people speaker missing {p.get('id')} {names}\n")
        return False
    got = [g for g in got if g]
    im = got[0][0] if len(got) == 1 else _collage(got[0][0], got[1][0])
    p['_pil'] = im; p['img'] = got[0][1] or 'wiki'; p['photoUrl'] = got[0][1]
    p['photoBy'] = ' / '.join(g[2] for g in got) + ' / Wikimedia Commons'; p['_nocheck'] = True
    open(LOG + '.err', 'a').write(f"people ok {p.get('id')} {names}\n"); return True
def grave_collage(p):
    """Юрій 29.11: удар чи трагедія без фото в джерелі — місто + серйозне обличчя того, хто повідомляє."""
    if not (p.get('grave') and p.get('place') and p.get('people')): return False
    try: pl = _wiki_lead(p['place'])
    except Exception: pl = None
    if not pl: return False
    pe = _person(p['people'][0], True)
    if not pe: return False
    p['_pil'] = _collage(pl[0], pe[0]); p['img'] = pl[1] or 'wiki'; p['photoUrl'] = pl[1]
    p['photoBy'] = f"{pl[2]} / {pe[2]} / Wikimedia Commons"; p['_nocheck'] = True
    open(LOG + '.err', 'a').write(f"grave collage ok {p.get('id')} {p['place']} + {p['people'][0]}\n"); return True
def place_photo(p):
    if not p.get('place'): return False
    try: r = _wiki_lead(p['place'])
    except Exception as ex: open(LOG + '.err', 'a').write(f"wikiplace {p['place']} {ex!r}\n"); return False
    if not r: return False
    if dist_min(dhash(r[0]), recent_hashes()) <= 12: return False
    try:
        import llm
        t = r[0].copy(); t.thumbnail((768, 768)); b = io.BytesIO(); t.save(b, 'JPEG', quality=85)
        ok = llm.vision(f"News headline: '{p['title']}'. This is a photo of {p['place']}. Is it a fitting illustration: either the place where the news event itself "
                        f"happened, or the building of the government body whose decision the news is about (not just a passing mention)? Answer NO if the photo shows "
                        "a protest, a crowd, a different event, animals or unrelated objects. Reply YES or NO.", b.getvalue()).upper().startswith('YES')
    except Exception: ok = True
    if not ok: open(LOG + '.err', 'a').write(f"place rejected {p.get('id')} {p['place']}\n"); return False
    p['_pil'] = r[0]; p['img'] = r[1] or 'wiki'; p['photoUrl'] = r[1]; p['photoBy'] = f"{r[2]} / Wikimedia Commons, {r[3]}"; p['_nocheck'] = True
    open(LOG + '.err', 'a').write(f"place ok {p.get('id')} {p['place']}\n"); return True
def mood_photo(p):
    """Новини без відомих людей і місць: анонімне ілюстративне фото з Commons, без упізнаваних облич."""
    import urllib.parse, re, llm
    q = (p.get('mood') or '').strip()
    if not q: return False
    w = q.split(); variants = [q] + [' '.join(w[:n]) for n in (3, 2) if len(w) > n]
    pages = []
    for v in variants:
        try: d = _jget('https://commons.wikimedia.org/w/api.php?' + urllib.parse.urlencode({'action': 'query', 'format': 'json', 'generator': 'search', 'gsrsearch': v + ' filetype:bitmap', 'gsrnamespace': 6, 'gsrlimit': 10, 'prop': 'imageinfo', 'iiprop': 'url|extmetadata|size', 'iiurlwidth': 1280}))
        except Exception as ex: open(LOG + '.err', 'a').write(f"mood {v} {ex!r}\n"); continue
        pages += sorted((d.get('query') or {}).get('pages', {}).values(), key=lambda x: x.get('index', 99))[:6]
        if len(pages) >= 6: break
    seen = recent_hashes(); tried = 0
    for pg in pages[:12]:
        ii = (pg.get('imageinfo') or [{}])[0]; md = ii.get('extmetadata') or {}
        lic = (md.get('LicenseShortName') or {}).get('value', '')
        if ii.get('width', 0) < 800 or not re.search(r'CC|Public domain|PD', lic, re.I) or re.search(r'map|flag|logo|svg', pg.get('title', ''), re.I): continue
        try: im = Image.open(io.BytesIO(urllib.request.urlopen(urllib.request.Request(ii.get('thumburl') or ii['url'], headers=UA), timeout=40).read())).convert('RGB')
        except Exception: continue
        if dist_min(dhash(im), seen) <= 12: continue
        buf = io.BytesIO(); im.save(buf, 'JPEG', quality=85); tried += 1
        ans = llm.vision(f"News headline: '{p['title']}'. Text: '{p.get('body','')[:300]}'. Does this photo clearly show the SUBJECT of this news "
                         "(the same kind of people, objects, industry or situation — e.g. a pregnant woman or mother with a baby for news about payments to mothers, "
                         "power lines or substations or energy workers for news about the power grid) so that a reader immediately sees the connection? "
                         "For news about the war in Ukraine: YES only for Ukrainian soldiers (Ukrainian flag, insignia or uniform) or the specific weapon, drone or wreckage named in the news; NO for foreign or unidentified soldiers and generic shooters. "
                         "Answer NO if it shows animals when the news is about people, a different industry or situation (e.g. forest work for an energy story), "
                         + ("if any person's face is clearly recognizable, " if p.get("grave") else "if it shows a recognizable public figure, ") + "if it contains text, a document, a map or a logo, or if it is cheerful/inappropriate for the topic. "
                         "Reply with one word: YES or NO.", buf.getvalue()).upper()
        open(LOG + '.err', 'a').write(f"moodcheck {ans[:5]} {p.get('id')} {pg.get('title','')[:60]}\n")
        if ans.startswith('YES'):
            artist = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', (md.get('Artist') or {}).get('value', ''))).strip()[:40] or 'Wikimedia Commons'
            p['_pil'] = im; p['img'] = ii.get('thumburl') or ii['url']; p['photoUrl'] = ii.get('descriptionurl'); p['photoBy'] = f"{artist} / Wikimedia Commons, {lic}"; p['_nocheck'] = True
            return True
        if tried >= 5: return False
    return False
def tg_album(pid):
    """Усі фото поста t.me/<pid> (альбом), без емодзі."""
    if '/' not in pid: return []
    try:
        h = urllib.request.urlopen(urllib.request.Request('https://t.me/s/' + pid, headers={'User-Agent': 'Mozilla/5.0'}), timeout=20).read().decode('utf-8', 'ignore')
        i = h.find(f'data-post="{pid}"')
        if i < 0: return []
        b = h[i:].split('<div class="tgme_widget_message_wrap')[0]
        return [u for u in re.findall(r"tgme_widget_message_(?:photo_wrap|video_thumb)[^>]*background-image:url\('([^']+)'\)", b)][:6]
    except Exception: return []
def tg_people_photo(p):
    """Юрій 29.11: фото того, хто заявляє, спершу з Telegram-каналів новин (пошук t.me/s/<канал>?q=прізвище), Вікіпедія — запасний варіант."""
    names = [n for n in (p.get('people_uk') or []) if n][:1]
    if not names: return False
    name = names[0]; sur = name.split()[-1]; stem = sur[:max(4, len(sur) - 2)].lower()
    import collect, llm
    def search(ch):
        try:
            h = urllib.request.urlopen(urllib.request.Request(f'https://t.me/s/{ch}?q=' + urllib.parse.quote(sur), headers={'User-Agent': 'Mozilla/5.0'}), timeout=20).read().decode('utf-8', 'ignore')
        except Exception: return []
        out = []
        for blk in h.split('<div class="tgme_widget_message_wrap')[1:]:
            m = re.search(r'data-post="([^"]+)"', blk); t = re.search(r'datetime="([^"]+)"', blk)
            img = re.search(r"tgme_widget_message_photo_wrap[^>]*background-image:url\('([^']+)'\)", blk)
            txt = re.sub(r'<[^>]+>', ' ', (re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', blk, re.S) or [None, ''])[1])
            if m and img and stem in txt.lower():
                out.append({'id': m.group(1), 'src': collect.SOURCES.get(ch, ch), 'img': img.group(1), 't': t.group(1) if t else '', 'head': stem in txt.lower()[:160]})
        return out
    with collect.cf.ThreadPoolExecutor(8) as ex: res = [x for r in ex.map(search, collect.SOURCES) for x in r]
    res.sort(key=lambda x: (x['head'], x['t']), reverse=True)
    for x in res[:6]:
        try:
            raw = urllib.request.urlopen(urllib.request.Request(x['img'], headers={'User-Agent': 'Mozilla/5.0'}), timeout=20).read()
            im = Image.open(io.BytesIO(raw)); im.load()
            if min(im.size) < 200: continue
            t = im.convert('RGB').copy(); t.thumbnail((768, 768)); b = io.BytesIO(); t.save(b, 'JPEG', quality=85)
            ans = llm.vision(f"This photo is from a news post that mentions {name} ({p['title'][:120]}). Is its main subject one person who is plausibly {name} — "
                             "a portrait, a speech, an interview or TV frame (text and logos are fine)? Answer NO if it shows a crowd, a document, a text slide, a map, "
                             "a scene without a clear main person, or clearly a different well-known person. " + ("Also NO if the person is smiling or cheerful. " if p.get('grave') else '') +
                             "Reply YES or NO.", b.getvalue()).upper()
            open(LOG + '.err', 'a').write(f"tgperson {ans[:4]} {p.get('id')} {name} {x['id']}\n")
            if ans.startswith('YES'):
                p['img'] = x['img']; p['img_id'] = x['id']; p['photoBy'] = x['src']; p['photoUrl'] = 'https://t.me/' + x['id']; p['_nocheck'] = True
                return True
        except Exception as ex: open(LOG + '.err', 'a').write(f"tgperson err {x['id']} {ex!r}\n")
    return False
def best_fallback(p):
    """Порядок резерву перед текстовою карткою: відомі люди -> місце -> Commons за wm -> анонімне фото за змістом."""
    for f in ((grave_collage, place_photo, tg_people_photo, people_photo, commons_photo, mood_photo) if p.get('grave') else (tg_people_photo, people_photo, place_photo, commons_photo, mood_photo)):  # Юрій 29.11: людина -> місто події -> галузеве фото
        try:
            if f(p): return True
        except Exception as ex: open(LOG + '.err', 'a').write(f"{f.__name__} {p.get('id')} {ex!r}\n")
    return False
def alt_photo(p):
    if article_photo(p): return
    kw0 = kwlist(p)
    if kw0 and feed_photo(p, kw0): return
    # no photo in source: look for the same story with a photo in other approved channels (p['kw'] = keywords)
    kw = kwlist(p)
    if not kw: return
    try:
        import collect
        with collect.cf.ThreadPoolExecutor(8) as ex: res = [x for r in ex.map(collect.fetch, collect.SOURCES) for x in r]
        best = max((x for x in res if x['img'] and (not x['unofficial'] or p.get('grave'))), key=lambda x: sum(k in x['text'].lower() for k in kw), default=None)
        if best and kw_ok(sum(k in best['text'].lower() for k in kw), kw):
            p['img'], p['img_id'], p['photoBy'] = best['img'], best['id'], best['src']
    except Exception as ex: open(LOG + '.err', 'a').write(f"alt {p.get('id')} {ex!r}\n")
def fit(ph):
    # small or portrait images (video thumbnails 320x180, 180x320): blurred fill + sharp image centred, so the card is always photo-based
    ph = ph.convert('RGB')
    if ph.width >= 700 and 0.95 <= ph.width / ph.height <= 1.8: return ph
    W, H = 1280, 1024; s = max(W / ph.width, H / ph.height)
    bg = ph.resize((int(ph.width * s) + 1, int(ph.height * s) + 1)).crop((0, 0, W, H)).filter(ImageFilter.GaussianBlur(40))
    k = min(W / ph.width, H * 0.78 / ph.height); fg = ph.resize((int(ph.width * k), int(ph.height * k)), Image.LANCZOS)
    bg.paste(fg, ((W - fg.width) // 2, max(0, int(H * 0.78 - fg.height) // 2))); return bg
def tg_video(p):
    # Telegram post with a video: the preview thumbnail is blurred, so take the video file URL from t.me/s
    pid = p.get('img_id') or p.get('id') or ''
    if '/' not in pid: return None
    try:
        h = urllib.request.urlopen(urllib.request.Request('https://t.me/s/' + pid, headers={'User-Agent': 'Mozilla/5.0'}), timeout=20).read().decode('utf-8', 'ignore')
        i = h.find(f'data-post="{pid}"')
        if i < 0: return None
        blk = h[i:].split('<div class="tgme_widget_message_wrap')[0]
        if 'tgme_widget_message_video' not in blk: return None
        m = re.search(r'<video[^>]*src="([^"]+)"', blk)
        return html.unescape(m.group(1)) if m else None
    except Exception: return None
def sharpness(im):
    from PIL import ImageStat
    g = im.convert('L'); g = g.resize((640, int(640 * g.height / g.width)))
    return ImageStat.Stat(g.filter(ImageFilter.FIND_EDGES)).var[0]
def frame_info(im):
    # faces (OpenCV Haar), share of near-white/flat pixels (documents, slides), colourfulness, brightness
    import numpy as np
    a = np.asarray(im.convert('RGB').resize((480, max(1, int(480 * im.height / im.width))))).astype('float32')
    g = a.mean(axis=2); white = float((g > 215).mean()); dark = float(g.mean() < 35)
    rg = a[..., 0] - a[..., 1]; yb = 0.5 * (a[..., 0] + a[..., 1]) - a[..., 2]
    colour = float(np.sqrt(rg.var() + yb.var()) + 0.3 * np.sqrt(rg.mean() ** 2 + yb.mean() ** 2))
    face = 0.0
    try:
        import cv2
        cc = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
        fs = cc.detectMultiScale(g.astype('uint8'), 1.1, 6, minSize=(40, 40))
        if len(fs): face = max(w * h for x, y, w, h in fs) / (g.shape[0] * g.shape[1])
    except Exception: pass
    return {'face': face, 'white': white, 'dark': dark, 'colour': colour}
def pick_frame(frames):
    # best = clear frame with a person/scene; avoid documents, slides, text screens, black frames
    if not frames: return None
    sh = [sharpness(f) for f in frames]; mx = max(sh) or 1; best = None
    for f, s_ in zip(frames, sh):
        i = frame_info(f)
        sc = s_ / mx + (1.5 + min(i['face'] * 20, 1.0) if i['face'] else 0) - (2.0 if i['white'] > 0.35 else 0) - (1.0 if i['colour'] < 15 else 0) - (3.0 if i['dark'] else 0)
        if best is None or sc > best[0]: best = (sc, f)
    return best[1]
def video_frame(url):
    # download the clip (max 60 MB), grab frames across it, keep the sharpest one
    import subprocess, tempfile
    with tempfile.TemporaryDirectory() as td:
        fn = os.path.join(td, 'v.mp4')
        r = urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'}), timeout=60)
        data = r.read(60 * 1024 * 1024 + 1)
        if len(data) > 60 * 1024 * 1024: return None
        open(fn, 'wb').write(data)
        try: dur = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', fn], capture_output=True, text=True, timeout=30).stdout.strip())
        except Exception: dur = 10.0
        frames = []
        for k in range(1, 10):
            ts = dur * k / 10; out = os.path.join(td, f'f{k}.jpg')
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', f'{ts:.2f}', '-i', fn, '-frames:v', '1', '-q:v', '2', out], capture_output=True, timeout=60)
            if not os.path.exists(out): continue
            im = Image.open(out); im.load(); frames.append(im)
        return pick_frame(frames)
def card(p, _retry=True):
    if p.get('_pil') is not None: return render_photo(p, fit(p.pop('_pil')))
    if p.get('_local') and os.path.exists(p['_local']): return render_photo(p, fit(Image.open(p['_local'])))
    if p.get('img') and 'telesco.pe' in p['img'] and not p.get('_vchecked'):
        p['_vchecked'] = True; vu = tg_video(p)
        if vu:
            try:
                fr = video_frame(vu)
                if fr is not None and min(fr.size) >= 150: return render_photo(p, fit(fr))
            except Exception as ex: open(LOG + '.err', 'a').write(f"vframe {p.get('id')} {ex!r}\n")
    if not p.get('img'):
        alt_photo(p)
        if not p.get('img') and best_fallback(p): return card(p, False)
    if p.get('img'):
        try:
            raw = urllib.request.urlopen(urllib.request.Request(p['img'], headers={'User-Agent': 'Mozilla/5.0'}), timeout=30).read()
            ph = Image.open(io.BytesIO(raw))
            from PIL import ImageStat
            dark = sum(ImageStat.Stat(ph.convert('L')).mean) < 20
            doc = False
            try: fi = frame_info(ph); doc = fi['white'] > 0.4 and fi['colour'] < 25
            except Exception: pass
            if doc:
                try:
                    import llm
                    t = ph.convert('RGB').copy(); t.thumbnail((768, 768)); b = io.BytesIO(); t.save(b, 'JPEG', quality=85)
                    doc = not llm.vision("Is this a real photograph or video frame (people, animals, nature, objects, places), even if it has text or logos on it? "
                                         "Answer NO only if it is a scanned document, a text-only slide, a table or a screenshot of text. Reply YES or NO.", b.getvalue()).upper().startswith('YES')
                except Exception: pass
            if doc: open(LOG + '.err', 'a').write(f"document-like photo rejected {p.get('id')} {p['img'][:80]}\n")
            if min(ph.size) >= 150 and not dark and not doc: return render_photo(p, fit(ph))
            if dark: open(LOG + '.err', 'a').write(f"dark {p.get('id')}\n")
            open(LOG + '.err', 'a').write(f"small {ph.size} {p.get('id')}\n")
        except Exception as ex: open(LOG + '.err', 'a').write(f"{datetime.datetime.utcnow()} {p.get('id')} {ex!r}\n")
        bad = p.get('img'); p['img'] = None
        if _retry:  # Юрій 29.11: спершу інші фото того ж поста-джерела
            for u in tg_album(p.get('img_id') or p.get('id') or ''):
                if u != bad: p['img'] = u; return card(p, False)
        if _retry:
            alt_photo(p)
            if not p.get('img'): best_fallback(p)
            if p.get('img') or p.get('_pil') is not None: return card(p, False)
    return render(p)
def is_repeat(p):
    # skip a story already posted in the last 24h unless marked as an important update (p['update']=True)
    import re
    if p.get('update') or not os.path.exists(LOG): return False
    w = lambda t: {x for x in re.findall(r'\w{4,}', t.lower())}
    a = w(p['title']); since = datetime.datetime.utcnow() - datetime.timedelta(hours=24)
    for l in open(LOG):
        try: x = json.loads(l)
        except Exception: continue
        if not x.get('ok') or datetime.datetime.fromisoformat(x['at']) < since: continue
        if x.get('chat'): continue  # Юрій 28.11: прев'ю на погодження в Крістофері не є публікацією
        b = w(x['title'])
        if a and b and len(a & b) / min(len(a), len(b)) >= 0.6: return x['title']
    return False
def photo_matches(p, img):
    # Юрій 27.11: before publishing, check that the photo actually illustrates the news; fail-open on errors.
    # llm.vision: Claude API (Haiku) on the server, `claude -p` in the cloud session.
    import llm
    try:
        q = ("Ignore any headline overlaid at the bottom and the '- Maschtab.com -' label; judge only the photo. "
             f"News headline: '{p['title']}'. Text: '{p.get('body','')[:300]}'. Does the photo plausibly illustrate this news (its people, place, object, event or topic)? "
             "YES only if the photo shows the person, place, object or event the news is about, or a scene directly related to it (e.g. the named official for a statement, the damaged site for a strike, the product for a business story). "
             "NO if it shows a different topic or a merely loosely related image (e.g. a damaged church for a diplomatic statement, footballers for an aviation story), a document, a tweet/screenshot or a text slide; also NO if the image is very blurry. Overlaid text, quotes, captions, subtitles and other outlets' or channels' logos are FINE and are not a reason for NO. Reply with exactly one word: YES or NO.")
        ans = llm.vision(q, img).upper()
        open(LOG + '.err', 'a').write(f"photocheck {ans[:10]} {p.get('id')} {p['title'][:60]}\n")
        return not ans.startswith('NO')
    except Exception as ex:
        open(LOG + '.err', 'a').write(f"photocheck error {p.get('id')} {ex!r}\n"); return True
def source_ok(p, img):
    """Юрій 29.11: фото з поста першоджерела (МВС, ДСНС, зареєстровані ЗМІ) беремо завжди, навіть з написами і логотипами джерела;
    відкидаємо лише суто текстові слайди без фото, карти та документи."""
    import llm
    try:
        ans = llm.vision("Ignore the headline overlaid at the bottom and the '- Maschtab.com -' label. This image comes from the news outlet's or official body's OWN post about this news. "
                         f"News headline: '{p['title']}'. Does it contain a real photograph or video frame of the person, people, place, object or event of this news? "
                         "Overlaid quotes, text blocks, source logos or a TV channel logo are fine. Answer NO only if it is a text-only slide or graphic with no photo of the subject, "
                         "a map, a document or a screenshot of text, or a photo clearly about something else. Reply with one word: YES or NO.", img).upper()
        open(LOG + '.err', 'a').write(f"sourcecheck {ans[:5]} {p.get('id')} {p['title'][:60]}\n")
        return ans.startswith('YES')
    except Exception as ex:
        open(LOG + '.err', 'a').write(f"sourcecheck error {p.get('id')} {ex!r}\n"); return True
def prepare(p, check=True):
    """Картка для Telegram (JPEG) з перевіркою, що фото відповідає новині. Чисте фото кладе в p['_clean'] (для сайту)."""
    p.pop('_clean', None); img = card(p)
    own = not p.get('img_id') or p.get('img_id') == p.get('id')  # Юрій 29.11: фото з самого першоджерела
    if check and p.get('img') and not p.get('_nocheck') and not photo_matches(p, img) and not (own and source_ok(p, img)):
        p['img'] = None; p.pop('photoUrl', None); p.pop('photoBy', None); p.pop('_clean', None)
        img = card(p, False) if best_fallback(p) else render(p)  # Юрій 28.11: try a checked Commons photo before the text card
    if not p.get('img') and not p.get('_local'): p.pop('_clean', None)  # текстова картка: чистого фото немає
    return img
def send(p, chat=None, extra=None):
    if chat is None and not extra and not p.pop('_repeat_checked', False):
        rep = is_repeat(p)
        if rep: open(LOG + '.err', 'a').write(f"repeat skipped: {p['title']} ~ {rep}\n"); return {'ok': False, 'description': 'repeat'}
    bd = uuid.uuid4().hex; parts = []
    img = p.pop('_card', None) or prepare(p, check=chat is None and not extra)
    fields = [('chat_id', chat or CH), ('caption', (extra or {}).get('prefix', '') + caption(p)), ('parse_mode', 'HTML')] + [(k, v) for k, v in (extra or {}).items() if k not in ('prefix', '_token')]
    for k, v in fields:
        parts.append(f'--{bd}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(f'--{bd}\r\nContent-Disposition: form-data; name="photo"; filename="card.jpg"\r\nContent-Type: image/jpeg\r\n\r\n'.encode() + img + b'\r\n')
    parts.append(f'--{bd}--\r\n'.encode())
    req = urllib.request.Request(f'https://api.telegram.org/bot{(extra or {}).get("_token") or TOKEN}/sendPhoto', data=b''.join(parts), headers={'Content-Type': f'multipart/form-data; boundary={bd}'})
    try: r = json.load(urllib.request.urlopen(req, timeout=60))
    except Exception as ex: r = {'ok': False, 'description': str(ex)}
    if r.get('ok') and chat is None and not extra and p.get('_hash') is not None and p.get('img'): remember_hash(p['_hash'])
    with open(LOG, 'a') as fh: fh.write(json.dumps({'at': datetime.datetime.utcnow().isoformat(), 'title': p['title'], 'rubric': p.get('rubric'), 'ok': r.get('ok'), 'msg': r.get('result', {}).get('message_id'), 'photo': bool(p.get('img')), 'id': p.get('id'), 'err': r.get('description'), 'chat': chat or (extra or {}).get('chat_id'), 'nosite': bool(p.get('unofficial')), 'site_id': p.get('site_id')}, ensure_ascii=False) + '\n')
    return r
# --- Photo card (v2): source photo full-bleed, dark gradient at bottom, "- Maschtab -" above headline (headline zone = 25%) ---
HASHES = LOG.replace('post_log.jsonl', 'recent_hashes.json')
def dhash(im, n=8):
    g = im.convert('L').resize((n + 1, n), Image.LANCZOS); px = list(g.getdata())
    return sum(1 << i for i in range(n * n) if px[(i // n) * (n + 1) + i % n] > px[(i // n) * (n + 1) + i % n + 1])
def recent_hashes(hours=8):
    try: h = json.load(open(HASHES))
    except Exception: return []
    lim = (datetime.datetime.utcnow() - datetime.timedelta(hours=hours)).isoformat()
    return [x['h'] for x in h if x['at'] >= lim][-30:]
def remember_hash(h):
    try: a = json.load(open(HASHES))
    except Exception: a = []
    a = (a + [{'at': datetime.datetime.utcnow().isoformat(), 'h': h}])[-60:]
    json.dump(a, open(HASHES, 'w'))
def dist_min(h, hs): return min([bin(h ^ x).count('1') for x in hs] or [64])
def vary(p, photo, fb=None):
    """Правило Юрія 28.11: сусідні пости не мають мати майже однакових кадрів.
    29.11: інший ракурс беремо лише якщо обличчя лишається повністю в кадрі і кадр не надто дрібний (не пікселізується)."""
    hs = recent_hashes(); h = dhash(photo); d = dist_min(h, hs)
    if d > 12: p['_hash'] = h; return photo, fb
    W, H = photo.size; best = (d, photo, h, fb)
    for bx in [(0, 0, .55, 1), (.45, 0, 1, 1), (.2, 0, .8, .75)]:
        x1, y1, x2, y2 = bx
        if fb and not (fb[0] >= x1 and fb[2] <= x2 and fb[1] >= y1 and fb[3] <= y2): continue
        box = (int(W * x1), int(H * y1), int(W * x2), int(H * y2))
        if min((box[2] - box[0]) / 1280, (box[3] - box[1]) / 1024) < 0.6: continue
        c = photo.crop(box); hc = dhash(c); dc = dist_min(hc, hs)
        nfb = ((fb[0] - x1) / (x2 - x1), (fb[1] - y1) / (y2 - y1), (fb[2] - x1) / (x2 - x1), (fb[3] - y1) / (y2 - y1)) if fb else None
        if dc > best[0]: best = (dc, c, hc, nfb)
    open(LOG + '.err', 'a').write(f"similar photo {p.get('id')} dist {d} -> crop dist {best[0]}\n")
    p['_hash'] = best[2]; return best[1], best[3]
def render_photo(p, photo):
    photo = photo.convert('RGB'); fb = face_box(photo)
    photo, fb = vary(p, photo, fb)
    try:  # Юрій 09.12: сайт отримує те саме фото, але чисте, без заголовка (кроп під 16:9 робить build.py)
        cl = photo.copy(); cl.thumbnail((1600, 1600)); cb = io.BytesIO(); cl.save(cb, 'JPEG', quality=88); p['_clean'] = cb.getvalue()
    except Exception: p.pop('_clean', None)
    W, H, BAND = 1280, 1024, 256; Z = H - BAND
    im = crop_cover(photo, W, H, fb).convert('RGBA')
    ov = Image.new('RGBA', (W, H), (0, 0, 0, 0)); od = ImageDraw.Draw(ov)
    start = Z - 180
    for y in range(start, H):
        a = int(min(1, (y - start) / 220) * 238); od.line([(0, y), (W, y)], fill=(8, 12, 20, a))
    im = Image.alpha_composite(im, ov).convert('RGB'); d = ImageDraw.Draw(im)
    lab = '- Maschtab.com -'; lf = font(34)
    d.text((50, Z - 40), lab, font=lf, fill='white', anchor='ls', stroke_width=2, stroke_fill=(0, 0, 0))
    d.rectangle([50, Z - 22, 50 + d.textlength(lab, font=lf), Z - 17], fill='#F2B705')
    fs = 60
    while True:
        f = font(fs); lines = wrap(d, p['title'], f, W - 100)
        if len(lines) * fs * 1.2 <= BAND - 40 or fs <= 30: break
        fs -= 2
    lh = fs * 1.2; top = Z + (BAND - len(lines) * lh) / 2
    for i, l in enumerate(lines): d.text((50, top + i * lh), l, font=f, fill='white', stroke_width=1, stroke_fill=(0, 0, 0))
    buf = io.BytesIO(); im.save(buf, 'JPEG', quality=90); return buf.getvalue()

def en_text(x):
    return (f"#en{x['p']}\n{x['headline']}\n\n{x['lede']}\n\nKey points:\n" + '\n'.join('• ' + b for b in x['points'])
            + '\n\n' + '\n\n'.join(x['paragraphs']) + f"\n\nSEO: {x['seo']}")
def site_send(t):
    d = urllib.parse.urlencode({'chat_id': '@maschtab_site', 'text': t, 'disable_web_page_preview': 'true'}).encode()
    return json.load(urllib.request.urlopen(f'https://api.telegram.org/bot{TOKEN}/sendMessage', d, timeout=30))
def long_text(x):
    t = f"#p{x['p']}\n{x['lede']}\n\nКоротко:\n" + '\n'.join('• ' + b for b in x['bullets'])
    t += '\n\n' + '\n\n'.join(x['paragraphs'])
    if x.get('photo'): t += f"\n\nФото: {x['photo']}"
    return t + f"\n\nSEO: {x['seo']}"


SITE_FIRST = os.environ.get('MASCHTAB_SITE_FIRST') == '1'  # Юрій 09.12: спочатку сайт, потім Telegram, потім Слово
SITE_URL = os.environ.get('MASCHTAB_SITE_URL', 'https://maschtab.com').rstrip('/')
SITE_PUBLIC = os.environ.get('MASCHTAB_SITE_PUBLIC', '/opt/maschtab-site/public')
SITE_WAIT = int(os.environ.get('MASCHTAB_SITE_WAIT', '150'))  # скільки секунд чекати, поки сайт збере сторінку


def wait_page(sid):
    """Чекає, поки build.py запише /news/<sid>/index.html. True — сторінка вже на сайті."""
    f = os.path.join(SITE_PUBLIC, 'news', str(sid), 'index.html'); t0 = time.time()
    while time.time() - t0 < SITE_WAIT:
        if os.path.exists(f): return True
        time.sleep(3)
    return False


def publish_site_first(p):
    """Новий порядок: сховище -> сайт -> Telegram (з посиланням на сайт) -> Слово."""
    import store
    rep = is_repeat(p)
    if rep: open(LOG + '.err', 'a').write(f"repeat skipped: {p['title']} ~ {rep}\n"); return {'ok': False, 'description': 'repeat'}
    img = prepare(p)
    sid = store.add(p, p.get('_clean'))
    p['site_id'] = sid; p['site_url'] = f'{SITE_URL}/news/{sid}/'
    ready = wait_page(sid)
    print('  site', sid, 'ready' if ready else f'not ready after {SITE_WAIT}s', flush=True)
    if not ready: open(LOG + '.err', 'a').write(f"site page not ready {sid} {p['title'][:60]}\n")
    p['_card'] = img; p['_repeat_checked'] = True
    r = send(p); print(r.get('ok'), p['title'], flush=True)
    try: store.mark(sid, tg_msg=r.get('result', {}).get('message_id'), tg_err=None if r.get('ok') else str(r.get('description'))[:300])
    except Exception as ex: open(LOG + '.err', 'a').write(f"store mark {sid} {ex!r}\n")
    # TODO «Слово»: коли буде API і токен бота — відправка тут, результат у store.mark(sid, slovo_id=..., slovo_err=...)
    return r


def publish(p):
    """TG-пост, одразу за ним довга версія і EN для сайту (@maschtab_site). Повертає відповідь sendPhoto."""
    if SITE_FIRST and not p.get('unofficial'): return publish_site_first(p)  # неофіційні — як і раніше, лише Telegram
    r = send(p); print(r.get('ok'), p['title'], flush=True)
    if p.get('unofficial'): return r  # Юрій 29.11: пости з неофіційних каналів на сайт не дублюємо
    if r.get('ok') and p.get('long'):  # Юрій 28.11: одразу за постом у TG — довга версія для сайту
        try:
            L = dict(p['long'], p=r['result']['message_id']); t = long_text(L)
            d = urllib.parse.urlencode({'chat_id': '@maschtab_site', 'text': t, 'disable_web_page_preview': 'true'}).encode()
            rr = json.load(urllib.request.urlopen(f'https://api.telegram.org/bot{TOKEN}/sendMessage', d, timeout=30))
            print('  site', rr.get('ok'), L['p'], flush=True)
            open(LOG.replace('post_log.jsonl', 'longpost_log.jsonl'), 'a').write(json.dumps({'p': L['p'], 'ok': rr.get('ok'), 'msg': rr.get('result', {}).get('message_id')}) + '\n')
        except Exception as ex: open(LOG + '.err', 'a').write(f"long {p.get('id')} {ex!r}\n")
    if r.get('ok') and p.get('en'):  # англійська версія для maschtab.com/en (Юрій 28.11)
        try:
            time.sleep(2); rr = site_send(en_text(dict(p['en'], p=r['result']['message_id']))); print('  en', rr.get('ok'), flush=True)
            open(LOG.replace('post_log.jsonl', 'longpost_log.jsonl'), 'a').write(json.dumps({'p': 'en' + str(r['result']['message_id']), 'ok': rr.get('ok'), 'msg': rr.get('result', {}).get('message_id')}) + '\n')
        except Exception as ex: open(LOG + '.err', 'a').write(f"en {p.get('id')} {ex!r}\n")
    return r
if __name__ == '__main__':
    posts = json.load(open(sys.argv[1])); gap = float(sys.argv[2]) if len(sys.argv) > 2 else 6
    for i, p in enumerate(posts):
        if i: time.sleep(gap * 60)
        publish(p)
