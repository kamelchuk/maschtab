# Спільний доступ до Claude для скриптів MASCHTAB.
# На сервері (є ANTHROPIC_API_KEY) — Claude API; у хмарній сесії без ключа — CLI `claude -p`, як і раніше.
import os, json, base64, subprocess, tempfile, datetime, threading

SONNET = 'claude-sonnet-5-5'
HAIKU = 'claude-haiku-5-5'
OPUS = 'claude-opus-5-5'
# $ за мільйон токенів (input, output) — для обліку витрат у usage_log.jsonl
PRICE = {SONNET: (2.0, 10.0), HAIKU: (0.10, 0.50), OPUS: (4.0, 20.0)}
D = os.environ.get('MASCHTAB_DIR', os.path.dirname(os.path.abspath(__file__)))
USAGE = os.path.join(D, 'usage_log.jsonl')
# Довгі версії для сайту (site/longform.py, Opus) пишуть свій облік сюди; він входить у спільний денний ліміт
SITE_USAGE = os.environ.get('MASCHTAB_SITE_USAGE', '/opt/maschtab-site/data/usage_log.jsonl')
DAILY_LIMIT = float(os.environ.get('MASCHTAB_DAILY_USD', '6.5'))  # запобіжник: понад цю суму за добу (UTC) запити до API зупиняються
_lock = threading.Lock(); _client = None

def api_mode(): return bool(os.environ.get('ANTHROPIC_API_KEY'))

def client():
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic(max_retries=4)  # ключ береться з ANTHROPIC_API_KEY
    return _client

def spent_today():
    """Витрати за добу (UTC): рушій + довгі версії сайту."""
    day = datetime.datetime.utcnow().strftime('%Y-%m-%d'); s = 0.0
    for f in dict.fromkeys([USAGE, SITE_USAGE]):
        try:
            for l in open(f):
                try: r = json.loads(l)
                except ValueError: continue
                if r.get('at', '').startswith(day): s += r.get('usd', 0)
        except (FileNotFoundError, PermissionError): pass
    return s

def _log(model, usage, tag):
    i = (usage.input_tokens or 0) + (getattr(usage, 'cache_creation_input_tokens', 0) or 0) * 1.25
    cr = getattr(usage, 'cache_read_input_tokens', 0) or 0
    pin, pout = PRICE.get(model, (2.0, 10.0))
    usd = (i * pin + cr * pin * 0.1 + usage.output_tokens * pout) / 1e6
    with _lock:
        open(USAGE, 'a').write(json.dumps({'at': datetime.datetime.utcnow().isoformat(), 'model': model, 'tag': tag,
                                           'in': usage.input_tokens, 'out': usage.output_tokens, 'usd': round(usd, 5)}) + '\n')

class BudgetExceeded(Exception): pass

def _guard():
    if spent_today() >= DAILY_LIMIT: raise BudgetExceeded(f'денний ліміт ${DAILY_LIMIT} вичерпано')

def parse(model, system, prompt, schema, max_tokens=8000, tag='', effort='low'):
    """Структурована відповідь (pydantic-модель). Лише API."""
    _guard()
    r = client().messages.parse(model=model, max_tokens=max_tokens, output_format=schema, output_config={'effort': effort},
                                system=[{'type': 'text', 'text': system, 'cache_control': {'type': 'ephemeral'}}],
                                messages=[{'role': 'user', 'content': prompt}])
    _log(model, r.usage, tag)
    if r.stop_reason == 'refusal' or r.parsed_output is None: return None
    return r.parsed_output

def text(prompt, model=SONNET, max_tokens=6000, tag='', timeout=240, effort='low'):
    """Звичайна текстова відповідь: API на сервері, CLI у хмарі."""
    if not api_mode():
        r = subprocess.run(['claude', '-p', prompt, '--model', model], capture_output=True, text=True, timeout=timeout, cwd='/tmp')
        return r.stdout
    _guard()
    r = client().messages.create(model=model, max_tokens=max_tokens, output_config={'effort': effort}, messages=[{'role': 'user', 'content': prompt}])
    _log(model, r.usage, tag)
    return ''.join(b.text for b in r.content if b.type == 'text')

def vision(question, jpeg, model=HAIKU, tag='photo'):
    """Відповідь моделі про картинку (очікуємо YES/NO). API: Haiku з картинкою; хмара: claude -p читає тимчасовий файл."""
    if not api_mode():
        fd, path = tempfile.mkstemp(suffix='.jpg', dir='/tmp'); os.write(fd, jpeg); os.close(fd)
        try:
            q = f'Open the image {path} with the Read tool. ' + question
            r = subprocess.run(['claude', '-p', '--model', SONNET, '--allowedTools', 'Read', '--', q], cwd='/tmp', capture_output=True, text=True, timeout=150)
            return r.stdout.strip()
        finally: os.unlink(path)
    _guard()
    r = client().messages.create(model=model, max_tokens=1024, output_config={'effort': 'low'}, messages=[{'role': 'user', 'content': [
        {'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/jpeg', 'data': base64.b64encode(jpeg).decode()}},
        {'type': 'text', 'text': question}]}])
    _log(model, r.usage, tag)
    return ''.join(b.text for b in r.content if b.type == 'text').strip().lstrip('*_ `')
