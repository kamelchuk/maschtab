"""Щоденна вибіркова перевірка AI-новин людиною (Юрій 10.12.2026).

Google (жовтень 2026) прямо вимагає, щоб людина перевіряла AI-тексти перед публікацією.
Раз на день бот @kristoferiusbot надсилає редакторам 5 випадкових новин сайту за добу:
  ✅ Вірно        — новина позначається як перевірена;
  ✏️ Є помилка    — бот просить відповісти текстом, що саме не так; Claude вносить правку
                    в заголовок, текст, довгу і EN-версії, а сайт показує «Оновлено …» і примітку про виправлення
                    (dateModified у розмітці Google).

  python3 review.py sample        # надіслати вибірку (таймер maschtab-review.timer, щодня о 10:00 за Києвом)

Env: KR_TOKEN, KR_OWNER, KR_REVIEWERS (chat id через кому; за замовчуванням KR_OWNER),
     MASCHTAB_REVIEW_N (скільки новин, 5).
"""
import os, sys, json, re, html, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import store

K = os.environ.get('KR_TOKEN', '')
OWNER = os.environ.get('KR_OWNER', '375005180')
REVIEWERS = [x.strip() for x in os.environ.get('KR_REVIEWERS', OWNER).split(',') if x.strip()]
N = int(os.environ.get('MASCHTAB_REVIEW_N', '5'))
SITE = os.environ.get('MASCHTAB_SITE_URL', 'https://maschtab.com').rstrip('/')
PEND = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'review_pending.json')


def api(m, body):
    r = urllib.request.Request(f'https://api.telegram.org/bot{K}/{m}', data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
    try: return json.load(urllib.request.urlopen(r, timeout=40))
    except Exception as e: return {'ok': False, 'description': str(e)}


def pload():
    try: return json.load(open(PEND))
    except Exception: return {}


def psave(d):
    tmp = PEND + '.tmp'; json.dump(d, open(tmp, 'w'), ensure_ascii=False); os.replace(tmp, PEND)


def is_reviewer(chat): return str(chat) in REVIEWERS


def card(d):
    t = [f"<b>{html.escape(d['title'])}</b>", '', html.escape(d.get('body', ''))[:2500], '',
         f"Сайт: {SITE}/news/{d['sid']}/", f"Джерело: {html.escape(d.get('src', ''))} {html.escape(d.get('link', ''))}"]
    return '\n'.join(t)


def send_sample():
    ids = store.sample(N)
    if not ids:
        for ch in REVIEWERS: api('sendMessage', {'chat_id': ch, 'text': '🔎 Вибіркова перевірка: за добу немає нових новин сайту.'})
        return 0
    for ch in REVIEWERS:
        api('sendMessage', {'chat_id': ch, 'text': f'🔎 Вибіркова перевірка дня: {len(ids)} випадкових новин. Звірте з джерелом і натисніть кнопку під кожною.'})
    for nid in ids:
        d = store.get(nid)
        if not d: continue
        kb = {'inline_keyboard': [[{'text': '✅ Вірно', 'callback_data': f'r:ok:{nid}'}, {'text': '✏️ Є помилка', 'callback_data': f'r:fix:{nid}'}]]}
        for ch in REVIEWERS:
            api('sendMessage', {'chat_id': ch, 'text': card(d), 'parse_mode': 'HTML', 'disable_web_page_preview': True, 'reply_markup': kb})
        store.review(nid, 'sent', None)
    return len(ids)


def who_name(u): return (u.get('first_name', '') + ' ' + u.get('last_name', '')).strip() or str(u.get('id'))


def button(act, nid, chat, user, mid):
    """Натискання кнопки під карткою. Повертає короткий текст для answerCallbackQuery."""
    nid = int(nid); d = store.get(nid)
    if not d: return 'Новину не знайдено'
    if act == 'ok':
        store.review(nid, 'ok', who_name(user))
        api('editMessageReplyMarkup', {'chat_id': chat, 'message_id': mid, 'reply_markup': {'inline_keyboard': [[{'text': '✅ Перевірено: ' + who_name(user)[:30], 'callback_data': 'done'}]]}})
        return '✅ Позначено як перевірене'
    r = api('sendMessage', {'chat_id': chat, 'text': f"✏️ Що не так у новині «{d['title'][:80]}»? Напишіть відповіддю на це повідомлення, що треба виправити.",
                            'reply_markup': {'force_reply': True, 'input_field_placeholder': 'Що виправити'}})
    if r.get('ok'):
        p = pload(); p[str(chat)] = {'nid': nid, 'mid': r['result']['message_id'], 'card': mid, 'at': time.time()}; psave(p)
    return 'Напишіть, що виправити'


def pending_for(m):
    """Чи це відповідь редактора з описом помилки. Повертає запис або None."""
    p = pload().get(str(m['chat']['id']))
    if not p or time.time() - p['at'] > 86400: return None
    rep = (m.get('reply_to_message') or {}).get('message_id')
    if rep == p['mid']: return p
    # редактор (не власник) може просто написати текст після натискання «Є помилка»
    if str(m['chat']['id']) != OWNER and not rep and time.time() - p['at'] < 1800: return p
    return None


PROMPT = ('Ти випусковий редактор українського новинного сайту Maschtab. Редактор-людина знайшов помилку в опублікованій новині. '
          'Внеси саме цю правку в усі версії новини (заголовок, короткий текст, довга версія, англійська версія, якщо вони є) і нічого більше не змінюй. '
          'Не додавай фактів, яких немає в правці або в новині. '
          'Поверни ЛИШЕ JSON з тими самими ключами, що й у новини (title, body, long, en — лише ті, що є), і ключем "note": '
          'одне коротке речення для читачів українською, що саме виправлено (наприклад «Виправлено дату засідання: 12 грудня, а не 11»).\n\n'
          'Правка редактора: «{fix}»\n\nНовина:\n{news}')


def apply_fix(p, text, user, say):
    import llm
    nid = p['nid']; d = store.get(nid)
    if not d: say('⚠️ Новину не знайдено.'); return
    cur = {k: d[k] for k in ('title', 'body', 'long', 'en') if d.get(k)}
    try:
        out = llm.text(PROMPT.format(fix=text, news=json.dumps(cur, ensure_ascii=False)), model=llm.SONNET, tag='review_fix', effort='medium')
        nd = json.loads(re.search(r'\{.*\}', out, re.S).group(0))
    except Exception as ex:
        say('⚠️ Не вдалося внести правку: ' + str(ex)[:150] + '. Спробуйте сформулювати інакше (відповіддю на картку).'); return
    note = (nd.pop('note', '') or 'Виправлено неточність.').strip()
    fields = {k: nd[k] for k in cur if nd.get(k)}
    # структура довгої та EN-версій має лишитися як була, інакше сайт не збере сторінку
    for k in ('long', 'en'):
        if k in fields and (not isinstance(fields[k], dict) or set(cur[k]) - set(fields[k])): fields.pop(k)
    store.correct(nid, fields, note, who_name(user))
    say(f"✅ Виправлено: {note}\nСторінка {SITE}/news/{nid}/ оновиться за 3–5 хвилин."
        + (f"\nПост у Telegram (t.me/maschtabua/{d['tg_msg']}) не змінювався: за потреби відредагуйте його вручну." if d.get('tg_msg') else ''))


def on_message(m, say):
    """Викликається з Крістофера для кожного повідомлення від редактора. True — повідомлення оброблено тут."""
    p = pending_for(m)
    if not p: return False
    text = (m.get('text') or '').strip()
    if not text: say('Напишіть текстом, що саме виправити.'); return True
    ps = pload(); ps.pop(str(m['chat']['id']), None); psave(ps)
    say('⏳ Вношу правку…')
    import threading
    threading.Thread(target=apply_fix, args=(p, text, m.get('from', {}), say), daemon=True).start()
    return True


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'sample': print('sent', send_sample())
    else: print(__doc__)
