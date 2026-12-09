#!/usr/bin/env python3
"""Перевірка з сервера: які джерела Масштабу читаються повністю (без обходу захисту від ботів).
Запуск на сервері:  /opt/maschtab-site/venv/bin/python /opt/maschtab-site/check_sources.py
Для кожного сайту: відкриваємо головну, беремо 1–2 свіжі статті з того ж домену і рахуємо, скільки тексту вдалося прочитати.
"""
import re, sys, os, html, urllib.request, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import longform

SITES = ['https://www.pravda.com.ua/news/', 'https://www.bbc.com/ukrainian', 'https://www.unian.ua/', 'https://suspilne.media/',
         'https://hromadske.ua/', 'https://edition.cnn.com/', 'https://www.kmu.gov.ua/news', 'https://www.rada.gov.ua/news/',
         'https://www.president.gov.ua/news/all', 'https://lb.ua/news', 'https://www.foxnews.com/', 'https://diia.gov.ua/news',
         'https://tsn.ua/', 'https://censor.net/ua/news/all', 'https://www.rbc.ua/', 'https://news.liga.net/ua', 'https://interfax.com.ua/',
         'https://nv.ua/ukr.html', 'https://24tv.ua/', 'https://www.radiosvoboda.org/news', 'https://www.dw.com/uk/', 'https://forbes.ua/news',
         'https://zaxid.net/', 'https://ru.euronews.com/', 'https://www.ukrinform.ua/', 'https://www.5.ua/', 'https://www.holosameryky.com/',
         'https://espreso.tv/', 'https://www.mod.gov.ua/news', 'https://www.kyivpost.com/', 'https://sud.ua/uk/news', 'https://www.epravda.com.ua/',
         'https://mfa.gov.ua/news', 'https://bank.gov.ua/ua/news', 'https://mvs.gov.ua/news', 'https://www.dsns.gov.ua/news']
UA = longform.UA


def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Language': 'uk,en;q=0.8'})
    try:
        with urllib.request.urlopen(req, timeout=20) as r: return r.status, r.read(1_500_000).decode('utf-8', 'replace')
    except urllib.error.HTTPError as ex: return ex.code, ''
    except Exception as ex: return type(ex).__name__, ''


def robots_ok(url):
    p = urllib.parse.urlsplit(url); st, txt = fetch(f'{p.scheme}://{p.netloc}/robots.txt')
    if st != 200: return '?'
    block, cur = False, False
    for line in txt.splitlines():
        l = line.split('#')[0].strip()
        if l.lower().startswith('user-agent:'): cur = l.split(':', 1)[1].strip() in ('*',)
        elif cur and l.lower().replace(' ', '') == 'disallow:/': block = True
    return 'забороняє' if block else 'ok'


def article_links(base, page):
    host = urllib.parse.urlsplit(base).netloc.replace('www.', '')
    out = []
    for u in re.findall(r'href="([^"#]+)"', page):
        u = urllib.parse.urljoin(base, html.unescape(u))
        sp = urllib.parse.urlsplit(u)
        if not sp.netloc.replace('www.', '').endswith(host) or u.rstrip('/') == base.rstrip('/'): continue
        path = sp.path
        if re.search(r'\.(png|jpe?g|gif|svg|webp|css|js|ico|xml|woff2?)$|/(ajax|tag|tags|author|event|images?|assets|category)/|_tag\d+', path, re.I): continue
        ok = (len(path) > 10 and re.search(r'\d{5,}', path)) or (len(path) > 25 and (re.search(r'\d{4,}', path) or path.count('-') + path.count('_') >= 3))
        if ok and u not in out: out.append(u)
    return out[:3]


def main():
    rows = []
    for s in SITES:
        st, page = fetch(s)
        cf = bool(re.search(r'cf-challenge|Just a moment\.\.\.|captcha', page[:5000], re.I))
        n, ex = 0, ''
        if st == 200 and not cf:
            for a in article_links(s, page):
                t = longform.article(a, skip=False)
                if len(t) > n: n, ex = len(t), a
        verdict = 'повний текст' if n >= 1500 else 'частково' if n >= 300 else 'захист від ботів' if (cf or st in (403, 429, 503)) else 'не читається'
        rows.append((s, st, robots_ok(s), n, verdict)); print(f'{verdict:16} {str(st):5} robots:{rows[-1][2]:9} {n:6} симв.  {s}', flush=True)
    print('\nПовний текст:', sum(r[4] == 'повний текст' for r in rows), 'з', len(rows))


if __name__ == '__main__':
    main()
