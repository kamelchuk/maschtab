"""Вечірні «Підсумки дня» (Юрій 10.12.2026, пункт 3 плану: власна додана цінність сайту).

О 21:00 за Києвом Claude обирає 10–15 головних новин дня зі сховища і пише короткий підсумок
лише з фактів цих новин. Чернетка приходить редакторам у бот @kristoferiusbot:
  ✅ Публікувати — підсумок з'являється на сайті /pidsumky/<дата>/ і (MASCHTAB_SUMMARY_TG=1) постом у @maschtabua;
  ✏️ Правка      — відповідь текстом, Claude вносить правку і надсилає нову чернетку;
  🔄 Інший варіант / ❌ Не публікувати.

  python3 summary.py make [YYYY-MM-DD]   # таймер maschtab-summary.timer, щодня о 21:00

Env: KR_SUMMARY_REVIEWERS (chat id через кому; за замовчуванням KR_OWNER) — окремо від KR_REVIEWERS вибіркової перевірки.
"""
import os, sys, json, re, html, time, datetime, urllib.request
from zoneinfo import ZoneInfo
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import store, review

KYIV = ZoneInfo('Europe/Kyiv')
SITE = review.SITE
TG = os.environ.get('MASCHTAB_SUMMARY_TG', '1') == '1'
MONTHS = ['січня', 'лютого', 'березня', 'квітня', 'травня', 'червня', 'липня', 'серпня', 'вересня', 'жовтня', 'листопада', 'грудня']
PEND = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'summary_pending.json')
# Юрій 24.12: перевірку новин отримують він і Юлія, а чернетку підсумків — окремий список (за замовчуванням лише власник)
REVIEWERS = [x.strip() for x in os.environ.get('KR_SUMMARY_REVIEWERS', review.OWNER).split(',') if x.strip()]


def is_reviewer(chat): return str(chat) in REVIEWERS


def today(): return datetime.datetime.now(KYIV).strftime('%Y-%m-%d')
def human(day): d = datetime.date.fromisoformat(day); return f'{d.day} {MONTHS[d.month - 1]}'


def bounds(day):
    d = datetime.datetime.combine(datetime.date.fromisoformat(day), datetime.time(), KYIV)
    return d.timestamp(), (d + datetime.timedelta(days=1)).timestamp()


PROMPT = ('Ти випусковий редактор українського новинного сайту Maschtab. Склади «Підсумки дня» за {day}.\n'
          'Із поданих новин обери від 10 до 15 найважливіших для читача в Україні (війна, рішення влади, економіка, енергетика, безпека, '
          'великі події у світі), без дублікатів однієї події. Порядок — за важливістю.\n'
          'Пиши лише те, що є в поданих новинах: жодних нових фактів, цифр, оцінок чи прогнозів.\n'
          'Поверни ЛИШЕ JSON: {{"intro": "2–3 речення про головне за день", "items": [{{"id": <номер новини>, "line": "одне речення, суть новини"}}]}}.\n'
          '{extra}\nНовини (номер | рубрика | заголовок | текст):\n{news}')


def compose(day, extra=''):
    import llm
    s, e = bounds(day)
    items = store.day_items(s, min(e, time.time()))
    if len(items) < 5: return None
    by_id = {d['sid']: d for d in items}
    def row(d): return ' | '.join([str(d['sid']), d.get('rubric', ''), d['title'], re.sub(r'\s+', ' ', d.get('body', ''))[:300]])
    news = '\n'.join(row(d) for d in items[-200:])
    out = llm.text(PROMPT.format(day=human(day), extra=extra, news=news), model=llm.SONNET, tag='summary', effort='medium', max_tokens=4000)
    data = json.loads(re.search(r'\{.*\}', out, re.S).group(0))
    picked = [{'id': int(x['id']), 'line': x['line'].strip(), 'title': by_id[int(x['id'])]['title'], 'rubric': by_id[int(x['id'])].get('rubric', '')}
              for x in data.get('items', []) if str(x.get('id', '')).isdigit() and int(x['id']) in by_id][:15]
    if len(picked) < 5: raise ValueError(f'модель обрала замало новин: {len(picked)}')
    return {'title': f'Підсумки дня, {human(day)}', 'intro': data['intro'].strip(), 'items': picked}


def preview_text(day, d):
    t = [f"📝 <b>{html.escape(d['title'])}</b> (чернетка)", '', html.escape(d['intro']), '']
    t += [f"• <a href=\"{SITE}/news/{x['id']}/\">{html.escape(x['line'])}</a>" for x in d['items']]
    return '\n'.join(t)[:4000]


def kb(day):
    return {'inline_keyboard': [[{'text': '✅ Публікувати', 'callback_data': f's:pub:{day}'}, {'text': '✏️ Правка', 'callback_data': f's:fix:{day}'}],
                                [{'text': '🔄 Інший варіант', 'callback_data': f's:redo:{day}'}, {'text': '❌ Не публікувати', 'callback_data': f's:no:{day}'}]]}


def send_draft(day, d):
    store.summary_save(day, d, 'draft')
    for ch in REVIEWERS:
        review.api('sendMessage', {'chat_id': ch, 'text': preview_text(day, d), 'parse_mode': 'HTML', 'disable_web_page_preview': True, 'reply_markup': kb(day)})


def make(day=None, extra=''):
    day = day or today()
    try: d = compose(day, extra)
    except Exception as ex:
        for ch in REVIEWERS: review.api('sendMessage', {'chat_id': ch, 'text': f'⚠️ Підсумки дня не вдалося скласти: {str(ex)[:200]}'})
        return False
    if not d:
        for ch in REVIEWERS: review.api('sendMessage', {'chat_id': ch, 'text': '📝 Підсумки дня: за сьогодні замало новин на сайті.'})
        return False
    send_draft(day, d); return True


def tg_post(day, d):
    tok = os.environ.get('MT_TOKEN')
    if not tok: return None
    t = [f"🗞 <b>{html.escape(d['title'])}</b>", '', html.escape(d['intro']), '']
    t += [f"• <a href=\"{SITE}/news/{x['id']}/\">{html.escape(x['line'])}</a>" for x in d['items']]
    t += ['', f'<a href="{SITE}/pidsumky/{day}/">Усі підсумки на сайті</a>']
    body = json.dumps({'chat_id': '@maschtabua', 'text': '\n'.join(t)[:4096], 'parse_mode': 'HTML', 'disable_web_page_preview': True}).encode()
    try: r = json.load(urllib.request.urlopen(urllib.request.Request(f'https://api.telegram.org/bot{tok}/sendMessage', data=body, headers={'Content-Type': 'application/json'}), timeout=40))
    except Exception: return None
    return r.get('result', {}).get('message_id') if r.get('ok') else None


def done_markup(chat, mid, note):
    review.api('editMessageReplyMarkup', {'chat_id': chat, 'message_id': mid, 'reply_markup': {'inline_keyboard': [[{'text': note[:60], 'callback_data': 'done'}]]}})


def button(act, day, chat, user, mid, say):
    """Кнопки під чернеткою (викликається з Крістофера у фоновому потоці)."""
    d = store.summary_get(day)
    if not d: say('Чернетку не знайдено.'); return
    if d['status'] != 'draft': say('Цю чернетку вже оброблено.'); return
    if act == 'pub':
        data = {k: d[k] for k in ('title', 'intro', 'items')}
        data['editor'] = review.who_name(user)
        store.summary_save(day, data, 'published')
        msg = tg_post(day, data) if TG else None
        if msg: store.summary_save(day, data, 'published', msg)
        done_markup(chat, mid, '✅ Опубліковано')
        say(f'✅ Підсумки опубліковано: {SITE}/pidsumky/{day}/ (з’являться за 3–5 хвилин)' + (f'\nTelegram: t.me/maschtabua/{msg}' if msg else ''))
    elif act == 'no':
        store.summary_save(day, {k: d[k] for k in ('title', 'intro', 'items')}, 'rejected'); done_markup(chat, mid, '❌ Не публікуємо'); say('❌ Підсумки дня не публікуємо.')
    elif act == 'redo':
        done_markup(chat, mid, '🔄 Готую інший варіант'); say('⏳ Готую інший варіант…')
        make(day, 'Зроби інший варіант: інший добір або формулювання, ніж попередній.')
    elif act == 'fix':
        r = review.api('sendMessage', {'chat_id': chat, 'text': '✏️ Що змінити в підсумках? Напишіть відповіддю на це повідомлення.',
                                       'reply_markup': {'force_reply': True, 'input_field_placeholder': 'Що змінити'}})
        if r.get('ok'):
            p = load(); p[str(chat)] = {'day': day, 'mid': r['result']['message_id'], 'card': mid, 'at': time.time()}; save(p)


def load():
    try: return json.load(open(PEND))
    except Exception: return {}


def save(d):
    tmp = PEND + '.tmp'; json.dump(d, open(tmp, 'w'), ensure_ascii=False); os.replace(tmp, PEND)


FIX = ('Ти випусковий редактор. Внеси правку редактора в «Підсумки дня» і нічого більше не змінюй. Не додавай фактів, яких немає в правці чи підсумках. '
       'Можна прибрати пункт або змінити порядок; нові пункти — лише якщо редактор назвав номер новини. '
       'Поверни ЛИШЕ JSON з тими самими ключами (title, intro, items з id і line).\n\nПравка: «{fix}»\n\nПідсумки:\n{cur}')


def apply_fix(p, text, say):
    import llm
    d = store.summary_get(p['day'])
    if not d or d['status'] != 'draft': say('Цю чернетку вже оброблено.'); return
    cur = {k: d[k] for k in ('title', 'intro', 'items')}
    try:
        out = llm.text(FIX.format(fix=text, cur=json.dumps(cur, ensure_ascii=False)), model=llm.SONNET, tag='summary_fix', effort='medium')
        nd = json.loads(re.search(r'\{.*\}', out, re.S).group(0))
        known = {x['id']: x for x in cur['items']}
        items = []
        for x in nd['items']:
            i = int(x['id']); base = known.get(i) or store.get(i)
            if base: items.append({'id': i, 'line': x['line'].strip(), 'title': base['title'], 'rubric': base.get('rubric', '')})
        if not items: raise ValueError('порожній список')
        new = {'title': nd.get('title') or cur['title'], 'intro': nd.get('intro') or cur['intro'], 'items': items[:15]}
    except Exception as ex:
        say('⚠️ Не вдалося внести правку: ' + str(ex)[:150]); return
    done_markup(p['chat'], p['card'], '✏️ Оновлено нижче')
    send_draft(p['day'], new)


def on_message(m, say):
    """Відповідь редактора з правкою до чернетки. True — оброблено тут."""
    ch = str(m['chat']['id']); p = load().get(ch)
    if not p or time.time() - p['at'] > 86400: return False
    if (m.get('reply_to_message') or {}).get('message_id') != p['mid']: return False
    text = (m.get('text') or '').strip()
    if not text: say('Напишіть текстом, що змінити.'); return True
    ps = load(); ps.pop(ch, None); save(ps)
    p['chat'] = m['chat']['id']; say('⏳ Вношу правку…')
    import threading
    threading.Thread(target=apply_fix, args=(p, text, say), daemon=True).start()
    return True


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'make': print('ok' if make(sys.argv[2] if len(sys.argv) > 2 else None) else 'no')
    else: print(__doc__)
