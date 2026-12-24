# Approval bot (@kristoferiusbot) running in the cloud. Daemon: python3 kristofer.py run ; ask: python3 kristofer.py ask posts.json
import json, sys, os, time, urllib.request, uuid
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import post, vmaschtab, threading, review, summary
FWD = []
K = os.environ['KR_TOKEN']; OWNER = os.environ.get('KR_OWNER', '375005180')
PEND = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pending.json')
def api(m, body):
    r = urllib.request.Request(f'https://api.telegram.org/bot{K}/{m}', data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
    try: return json.load(urllib.request.urlopen(r, timeout=40))
    except Exception as e: return {'ok': False, 'description': str(e)}
def load(): return json.load(open(PEND)) if os.path.exists(PEND) else {}
def save(d): json.dump(d, open(PEND, 'w'), ensure_ascii=False)
def ask(p):
    key = uuid.uuid4().hex[:8]; d = load(); d[key] = p; save(d)
    kb = json.dumps({'inline_keyboard': [[{'text': '✅ Так', 'callback_data': 'y:' + key}, {'text': '❌ Ні', 'callback_data': 'n:' + key}]]})
    r = post.send(dict(p), chat=OWNER, extra={'prefix': '🟡 Потребує погодження (резонанс)\n\n', 'reply_markup': kb, '_token': K})
    if r.get('ok'): d = load(); d[key]['_mid'] = r['result']['message_id']; save(d)
    return key, r.get('ok')
def decide(key, a):
    d = load(); p = d.pop(key, None); save(d)
    if not p: return 'Вже оброблено'
    if a == 'y':
        p2 = {k: v for k, v in p.items() if k != '_mid'}; r = post.publish(p2)  # разом із довгою версією та EN для сайту
        note = f"✅ Опубліковано: t.me/maschtabua/{r['result']['message_id']}" if r.get('ok') else '⚠️ Помилка: ' + str(r.get('description'))
        if not r.get('ok'): d = load(); d[key] = p; save(d); return note + ' (спробуйте ще раз)'
    else: note = '❌ Відхилено'
    if p.get('_mid'): api('editMessageReplyMarkup', {'chat_id': OWNER, 'message_id': p['_mid'], 'reply_markup': {'inline_keyboard': [[{'text': note[:60], 'callback_data': 'done'}]]}})
    with open(PEND + '.log', 'a') as f: f.write(json.dumps({'t': time.time(), 'title': p['title'], 'a': a, 'note': note}, ensure_ascii=False) + '\n')
    return note
POLLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'polls.json')
def pload(): return json.load(open(POLLS)) if os.path.exists(POLLS) else {}
def psave(d): json.dump(d, open(POLLS, 'w'), ensure_ascii=False)
def ask_polls(batch, at_utc, label):
    # batch: list of {"q":..., "options":[...]}; at_utc: ISO time to publish chosen poll
    key = uuid.uuid4().hex[:6]; d = pload(); d[key] = {'batch': batch, 'at': at_utc, 'label': label, 'chosen': None, 'done': False}; psave(d)
    lines = [f'🗳 Опитування на {label}. Оберіть одне:']
    for i, p in enumerate(batch, 1): lines.append(f"\n{i}. {p['q']}\n" + '\n'.join('   • ' + o for o in p['options']))
    kb = {'inline_keyboard': [[{'text': str(i), 'callback_data': f'p:{key}:{i}'} for i in range(1, len(batch) + 1)], [{'text': '❌ Жодне', 'callback_data': f'p:{key}:0'}]]}
    r = api('sendMessage', {'chat_id': OWNER, 'text': '\n'.join(lines), 'reply_markup': kb}); return key, r.get('ok')
def poll_choose(key, i):
    d = pload(); e = d.get(key)
    if not e or e['done']: return 'Вже оброблено'
    if i == 0: e['done'] = True; psave(d); return '❌ Опитування не публікуємо'
    e['chosen'] = i - 1; psave(d); return f"✅ Опублікую о {e['label']}: {e['batch'][i-1]['q']}"
def _kb8(key, e):
    nums = [i for i in range(1, len(e['batch']) + 1) if i - 1 not in e['picked']]
    rows = [[{'text': str(i), 'callback_data': f'q:{key}:{i}'} for i in nums[j:j + 4]] for j in range(0, len(nums), 4)]
    return {'inline_keyboard': rows + [[{'text': '❌ Скасувати', 'callback_data': f'q:{key}:0'}]]}
def ask_polls8(batch, slots):
    # Юрій 28.11: 8 пропозицій, обрати 4; порядок натискання = порядок виходу за слотами
    key = uuid.uuid4().hex[:6]; d = pload(); d[key] = {'batch': batch, 'slots': slots, 'picked': [], 'done': False}; psave(d)
    lines = ['🗳 Опитування дня: оберіть 4 з 8. Порядок натискання = порядок виходу: ' + ', '.join(sl[1] for sl in slots) + '.']
    for i, p in enumerate(batch, 1): lines.append(f"\n{i}. {p['q']}\n" + '\n'.join('   • ' + o for o in p['options']))
    txt = '\n'.join(lines)
    if len(txt) > 4000: txt = txt[:3990] + '…'
    r = api('sendMessage', {'chat_id': OWNER, 'text': txt, 'reply_markup': _kb8(key, d[key])})
    if r.get('ok'): d = pload(); d[key]['_mid'] = r['result']['message_id']; psave(d)
    return key, r.get('ok')
def poll_pick(key, i):
    d = pload(); e = d.get(key)
    if not e or e.get('done'): return 'Вже оброблено'
    if i == 0:
        e['done'] = True; psave(d); note = '❌ Решту опитувань скасовано'
    else:
        if i - 1 in e['picked']: return 'Це вже обрано'
        sl = e['slots'][len(e['picked'])]; e['picked'].append(i - 1)
        d[f"{key}_{len(e['picked'])}"] = {'batch': [e['batch'][i - 1]], 'at': sl[0], 'label': sl[1], 'chosen': 0, 'done': False}
        if len(e['picked']) >= len(e['slots']): e['done'] = True
        psave(d); note = f"✅ {sl[1]}: {e['batch'][i - 1]['q']}"
    if e.get('_mid'):
        kb = {'inline_keyboard': [[{'text': 'Готово: обрано ' + str(len(e['picked'])), 'callback_data': 'done'}]]} if e['done'] else _kb8(key, e)
        api('editMessageReplyMarkup', {'chat_id': OWNER, 'message_id': e['_mid'], 'reply_markup': kb})
    if i: api('sendMessage', {'chat_id': OWNER, 'text': note})
    return note
def poll_tick():
    d = pload(); now = time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime()); ch = False
    for k, e in d.items():
        if not e.get('done') and e.get('chosen') is not None and now >= e['at']:
            p = e['batch'][e['chosen']]
            r = urllib.request.urlopen(urllib.request.Request(f"https://api.telegram.org/bot{post.TOKEN}/sendPoll", data=json.dumps({'chat_id': post.CH, 'question': p['q'], 'options': [{'text': o} for o in p['options']], 'is_anonymous': True}).encode(), headers={'Content-Type': 'application/json'}), timeout=30)
            res = json.load(r); e['done'] = True; e['msg'] = res.get('result', {}).get('message_id'); ch = True
            api('sendMessage', {'chat_id': OWNER, 'text': f"🗳 Опитування опубліковано: t.me/maschtabua/{e.get('msg')}" if res.get('ok') else '⚠️ ' + str(res.get('description'))})
    if ch: psave(d)
def run():
    off = 0
    while True:
        try: poll_tick()
        except Exception as ex: open(PEND + '.err', 'a').write(repr(ex) + '\n')
        r = api('getUpdates', {'offset': off, 'timeout': 20, 'allowed_updates': ['message', 'callback_query']})
        for u in r.get('result', []):
            off = u['update_id'] + 1
            cq = u.get('callback_query'); m = u.get('message')
            # Юрій 10.12: щоденна вибіркова перевірка новин (кнопки під картками і відповіді редакторів)
            if cq and review.is_reviewer(cq['from']['id']) and cq.get('data', '').startswith('r:'):
                _, act, nid = cq['data'].split(':', 2)
                note = review.button(act, nid, cq['message']['chat']['id'], cq['from'], cq['message']['message_id'])
                api('answerCallbackQuery', {'callback_query_id': cq['id'], 'text': note[:190]}); continue
            # Юрій 10.12: «Підсумки дня» — кнопки під чернеткою і правки відповіддю
            if cq and summary.is_reviewer(cq['from']['id']) and cq.get('data', '').startswith('s:'):
                _, act, day = cq['data'].split(':', 2); ch = cq['message']['chat']['id']
                api('answerCallbackQuery', {'callback_query_id': cq['id'], 'text': '⏳'})
                threading.Thread(target=summary.button, args=(act, day, ch, cq['from'], cq['message']['message_id'],
                                 lambda s, ch=ch: api('sendMessage', {'chat_id': ch, 'text': s})), daemon=True).start(); continue
            if m and (review.is_reviewer(m['chat']['id']) or summary.is_reviewer(m['chat']['id'])):
                ch = m['chat']['id']; say_r = lambda s, ch=ch: api('sendMessage', {'chat_id': ch, 'text': s})
                if (summary.is_reviewer(ch) and summary.on_message(m, say_r)) or (review.is_reviewer(ch) and review.on_message(m, say_r)): continue
            # Юрій 24.12: щоб додати редактора до розсилок, він пише боту «Старт», а власник отримує його chat id
            if m and m['chat'].get('type') == 'private' and str(m['chat']['id']) != OWNER and (m.get('text') or '').strip().lower().lstrip('/').startswith(('start', 'старт')):
                fr = m.get('from', {}); who = review.who_name(fr) + (f" (@{fr['username']})" if fr.get('username') else '')
                api('sendMessage', {'chat_id': OWNER, 'text': f"👋 Боту написав(ла) {who}. Chat id: {m['chat']['id']}"})
                api('sendMessage', {'chat_id': m['chat']['id'], 'text': 'Вітаємо! Це службовий бот редакції Maschtab. Ваш запит передано редакції.'}); continue
            if cq and str(cq['from']['id']) == OWNER and cq.get('data', '').startswith('v:'):
                _, act, key = cq['data'].split(':', 2); api('answerCallbackQuery', {'callback_query_id': cq['id'], 'text': '⏳'})
                say = lambda s: api('sendMessage', {'chat_id': OWNER, 'text': s})
                threading.Thread(target=vmaschtab.button, args=(K, act, key, say), daemon=True).start(); continue
            if cq and str(cq['from']['id']) == OWNER:
                a, _, key = cq.get('data', '').partition(':')
                if a == 'p': k2, _, i = key.partition(':'); note = poll_choose(k2, int(i))
                elif a == 'q': k2, _, i = key.partition(':'); note = poll_pick(k2, int(i))
                elif a in ('y', 'n') and key:
                    # Юрій 28.11: миттєвий відгук на кнопку, публікація (фото, довга версія, EN) іде у фоні
                    api('answerCallbackQuery', {'callback_query_id': cq['id'], 'text': '⏳ Публікую…' if a == 'y' else '❌ Відхилено'})
                    def _bg(k=key, a=a):
                        n = decide(k, a)
                        if a == 'y': api('sendMessage', {'chat_id': OWNER, 'text': n})
                    threading.Thread(target=_bg, daemon=True).start(); continue
                else: note = 'ok'
                api('answerCallbackQuery', {'callback_query_id': cq['id'], 'text': note[:190]})
            elif m and str(m['chat']['id']) == OWNER:
                say = lambda s: api('sendMessage', {'chat_id': OWNER, 'text': s})
                if m.get('forward_origin') or m.get('forward_date'):
                    FWD.append(m); FWD[:] = [x for x in FWD if time.time() - x.get('date', 0) < 3600][-20:]; continue
                rep = (m.get('reply_to_message') or {}).get('message_id'); dkey = vmaschtab.by_mid(rep) if rep else None
                if not dkey and not m.get('photo'):
                    ds = vmaschtab.dload()
                    if len(ds) == 1 and not (m.get('text') or '').strip().lower().startswith(('так', 'ні', 'да', 'нет', 'ok', 'ок', '+', '-')) and not vmaschtab.is_cmd(m.get('text')): dkey = list(ds)[0]
                if dkey:
                    if m.get('photo'): threading.Thread(target=vmaschtab.set_photo, args=(K, dkey, m['photo'][-1]['file_id'], say), daemon=True).start(); continue
                    tt = (m.get('text') or '').strip()
                    if m.get('voice'):
                        try: tt = vmaschtab.transcribe(K, m['voice']['file_id'])
                        except Exception as ex: say('⚠️ Не вдалося розпізнати голосове: ' + str(ex)[:150]); continue
                    if tt.lower().startswith(('так', 'публікуй', 'погоджено', 'ок', 'ok', '+')): threading.Thread(target=vmaschtab.button, args=(K, 'pub', dkey, say), daemon=True).start(); continue
                    if tt.lower().startswith(('ні', 'скасуй', 'не публікуй')):
                        ds = vmaschtab.dload(); ds.pop(dkey, None); vmaschtab.dsave(ds); say('❌ Чернетку скасовано.'); continue
                    if tt: say(f'✏️ Вношу правку: «{tt}»…'); threading.Thread(target=vmaschtab.edit, args=(K, dkey, tt, say), daemon=True).start(); continue
                t = (m.get('text') or '').strip().lower()
                if m.get('voice'):
                    try: t = vmaschtab.transcribe(K, m['voice']['file_id'])
                    except Exception as ex: t = ''; say('⚠️ Не вдалося розпізнати голосове: ' + str(ex)[:150])
                    if not vmaschtab.is_cmd(t): say(f'🎙 Почув: «{t}». Команду «В Масштаб» не розпізнав.'); continue
                if vmaschtab.is_cmd(t):
                    if not FWD: say('Спершу перешліть пост, а потім напишіть «В Масштаб».'); continue
                    items = FWD[:]; FWD.clear(); say(f'⏳ Прийняв ({len(items)} повід.). Роблю рерайт, за хвилину надішлю перегляд…')
                    threading.Thread(target=vmaschtab.process, args=(K, items, say), daemon=True).start(); continue
                a = 'y' if t.startswith(('так', 'да', 'yes', 'ок', 'ok', '+')) else 'n' if t.startswith(('ні', 'нет', 'no', '-')) else None
                if a:
                    d = load(); keys = list(d)
                    rep = m.get('reply_to_message', {}).get('message_id')
                    if rep: keys = [k for k, v in d.items() if v.get('_mid') == rep]
                    notes = [d[k]['title'] + ' — ' + decide(k, a) for k in keys]
                    api('sendMessage', {'chat_id': OWNER, 'text': '\n'.join(notes) or 'Немає новин, що чекають на погодження.'})
        if not r.get('ok'): time.sleep(5)
if __name__ == '__main__':
    if sys.argv[1] == 'run': run()
    elif sys.argv[1] == 'polls8': print(ask_polls8(json.load(open(sys.argv[2])), json.load(open(sys.argv[3]))))
    elif sys.argv[1] == 'polls': print(ask_polls(json.load(open(sys.argv[2])), sys.argv[3], sys.argv[4]))
    else:
        for p in json.load(open(sys.argv[2])): print(ask(p))
