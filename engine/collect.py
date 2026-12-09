# Cloud collector: python3 collect.py SINCE_MIN  -> prints JSON list of fresh posts (needs t.me + cdn*.telesco.pe allowed)
import re, sys, json, html, urllib.request, datetime, concurrent.futures as cf
UNOFFICIAL = {'times_ukraina','truexanewsua','insiderUKR'}  # only resonant photo/video items, confirm with 2nd source, approval via Kristofer
SOURCES = {'OP_UA':'Офіс Президента','verkhovnaradaukrainy':'Верховна Рада України','ministry_of_defense_ua':'Міноборони України',
 'Kyrylo_Budanov_Official':'Кирило Буданов','MOF_ua':'Мінфін України','energyofukraine':'Міненерго','nab_ukraine':'НАБУ','diia_gov':'Дія',
 'suspilnenews':'Суспільне','ukrinform_news':'Укрінформ','ukrpravda_news':'Українська правда','hromadske_ua':'hromadske',
 'rbc_ukraine':'РБК-Україна','espresotb':'Еспресо','bbcukrainian':'BBC News Україна','censor_net':'Цензор.НЕТ',
 'interfaxua':'Інтерфакс-Україна','liganet':'LIGA.net','holosameryky':'Голос Америки','KyivPost_official':'Kyiv Post','zaxidnet':'ZAXID.NET',
 'novynylive':'Новини.LIVE','svoboda_radio':'Радіо Свобода','kyivoda':'Київська ОВА','dsns_telegram':'ДСНС України','mvs_ukraine':'МВС України',
 'pgo_gov_ua':'Офіс Генпрокурора','DBRgovua':'ДБР','GeneralStaffZSU':'Генштаб ЗСУ','SBUkr':'СБУ','V_Zelenskiy_official':'Володимир Зеленський',
 'channel24_ua':'24 Канал','epravda':'Економічна правда','nvua_official':'NV','nbu_ua':'НБУ','sudua':'Судово-юридична газета',
 'Ukraine_MFA':'МЗС України','minjustofficial':'Мінʼюст України','mineconomdevua':'Мінекономіки України','UAmonogram':'МОН України',
 'mozofficial':'МОЗ України','mintsyfra':'Мінцифри','minsocUA':'Мінсоцполітики','mcscukraine':'Мінкульт','minmolodsport':'Мінмолодьспорту',
 'minveteranivUA':'Мінветеранів','minregionua':'Мінгромад і ВПО','MinInfraUA':'Мінвідновлення',
 'nssmc_ukraine':'НКЦПФР','neurc':'НКРЕКП','usembkyiv':'Посольство США в Україні',
 'naukaua':'NAUKA.UA',
 'times_ukraina':'Times of Ukraine','truexanewsua':'Труха Україна','insiderUKR':'Інсайдер UA'}
def strip(s):
    s = re.sub(r'<br\s*/?>', '\n', s); s = re.sub(r'<[^>]+>', '', s); return html.unescape(s).strip()
def fetch(ch):
    try: h = urllib.request.urlopen(urllib.request.Request('https://t.me/s/' + ch, headers={'User-Agent': 'Mozilla/5.0'}), timeout=20).read().decode('utf-8', 'ignore')
    except Exception: return []
    out = []
    for blk in h.split('<div class="tgme_widget_message_wrap')[1:]:
        m = re.search(r'data-post="([^"]+)"', blk); t = re.search(r'datetime="([^"]+)"', blk)
        txt = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', blk, re.S)
        if not (m and t and txt): continue
        links = [html.unescape(u) for u in re.findall(r'href="(https?://[^"]+)"', txt.group(1)) if 't.me/' not in u]
        img = re.search(r"tgme_widget_message_(?:photo_wrap|video_thumb)[^>]*background-image:url\('([^']+)'\)", blk)
        out.append({'id': m.group(1), 'src': SOURCES[ch], 'unofficial': ch in UNOFFICIAL, 't': t.group(1), 'img': img.group(1) if img else None, 'links': links[:2], 'text': strip(txt.group(1))[:900]})
    return out
if __name__ == '__main__':
    since = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=float(sys.argv[1] if len(sys.argv) > 1 else 60))
    with cf.ThreadPoolExecutor(8) as ex: res = [p for r in ex.map(fetch, SOURCES) for p in r]
    res = [p for p in res if datetime.datetime.fromisoformat(p['t']) >= since]
    res.sort(key=lambda p: p['t'], reverse=True)
    json.dump(res, sys.stdout, ensure_ascii=False, indent=0)
