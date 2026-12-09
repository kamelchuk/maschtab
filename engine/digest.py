# python3 digest.py START_UTC END_UTC "заголовок"   -> posts digest to @maschtabua (MT_TOKEN env); --dry prints only
import json, sys, os, html, urllib.request, datetime
D = os.path.dirname(os.path.abspath(__file__))
ORDER = [('Війна','⚔️ Війна'),('Офіційно','🏛 Офіційно'),('Політика','🌍 Політика'),('Світ','🌍 Політика'),('Економіка','💰 Економіка'),('Енергетика','⚡️ Енергетика'),
         ('Київ','🏙 Київ'),('Суспільство','👥 Суспільство і життя'),('Життя','👥 Суспільство і життя'),('Спорт','⚽️ Спорт'),('Технології','🔬 Наука і технології'),('Наука і технології','🔬 Наука і технології')]
def build(start, end, head, per=5):
    rows = [json.loads(l) for l in open(os.path.join(D, 'post_log.jsonl'))]
    rows = [r for r in rows if r.get('ok') and r.get('msg') and start <= r['at'][:19] < end]
    groups = {}
    for r in rows:
        g = dict(ORDER).get(r.get('rubric') or '', '📰 Інше'); groups.setdefault(g, []).append(r)
    out = [f'<b>🗞 {html.escape(head)}</b>']
    for g in dict.fromkeys([v for _, v in ORDER] + ['📰 Інше']):
        if g not in groups: continue
        out.append(f'\n<b>{g}</b>')
        for r in groups[g][-per:]:
            out.append(f'• <a href="https://t.me/maschtabua/{r["msg"]}">{html.escape(r["title"])}</a>')
    out.append('\n<i>Масштаб | Новини. Україна — @maschtabua</i>')
    t = '\n'.join(out)
    while len(t) > 4000 and per > 1: per -= 1; t = build(start, end, head, per)
    return t
if __name__ == '__main__':
    t = build(sys.argv[1], sys.argv[2], sys.argv[3])
    if '--dry' in sys.argv: print(t); sys.exit()
    b = json.dumps({'chat_id': '@maschtabua', 'text': t, 'parse_mode': 'HTML', 'disable_web_page_preview': True}).encode()
    r = json.load(urllib.request.urlopen(urllib.request.Request(f"https://api.telegram.org/bot{os.environ['MT_TOKEN']}/sendMessage", data=b, headers={'Content-Type': 'application/json'})))
    print(r.get('ok'), r.get('result', {}).get('message_id'), r.get('description'))
