#!/usr/bin/env python3
"""Итоги года в универе — всё в одном: вход в Пульс, сборка и просмотр.

    python3 wrapped.py

Спросит логин, пароль и код (из почты или МАКС), соберёт страницу и откроет её в браузере.
Нужен только Python 3.8+, ничего ставить не надо. Пароль никуда не сохраняется;
кука входа лежит в cookie.txt рядом со скриптом (живёт ~2 недели), чтобы при повторном
запуске не входить заново. Удалите этот файл, если компьютер чужой.
"""
import getpass, html.parser, http.cookiejar, http.server, os, socketserver, subprocess, sys, threading, time
import urllib.parse, urllib.request, webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
COOKIE_FILE = os.path.join(HERE, 'cookie.txt')
SITE = os.path.join(HERE, 'site')
LOGIN_URL = 'https://pulse.mirea.ru/api/auth/login?redirectUri=https%3A%2F%2Fpulse.mirea.ru%2Fservices&rememberMe=True'
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36'


# ---------- разбор HTML-форм Keycloak
class Forms(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(); self.forms = []; self.cur = None; self.text = []; self.err = []; self._err = 0
    def handle_starttag(self, tag, a):
        a = dict(a)
        if tag == 'form':
            self.cur = {'action': a.get('action', ''), 'method': (a.get('method') or 'get').lower(), 'inputs': [], 'buttons': []}
            self.forms.append(self.cur)
        elif tag in ('input', 'button') and self.cur is not None:
            typ = (a.get('type') or ('submit' if tag == 'button' else 'text')).lower()
            item = (a.get('name'), a.get('value', ''), typ, a.get('id', ''))
            (self.cur['buttons'] if typ == 'submit' else self.cur['inputs']).append(item)
        cls = (a.get('class') or '') + ' ' + (a.get('id') or '')
        if any(x in cls for x in ('input-error', 'alert-error', 'kc-feedback-text', 'error-message')): self._err += 1
    def handle_endtag(self, tag):
        if tag == 'form': self.cur = None
    def handle_data(self, d):
        d = d.strip()
        if d:
            self.text.append(d)
            if self._err: self.err.append(d); self._err = 0

def parse(page):
    p = Forms(); p.feed(page); return p

def ask(prompt, secret=False):
    try:
        v = getpass.getpass(prompt) if secret else input(prompt)
    except (EOFError, KeyboardInterrupt):
        sys.exit('\nотменено')
    return v.strip()

def code_from_user(hint):
    # для агентов: PULSE_CODE_FILE — путь к файлу, куда положат код (ждём до 10 минут)
    f = os.environ.get('PULSE_CODE_FILE')
    if f:
        print(hint + f'\n(жду код в файле {f})', flush=True)
        for _ in range(600):
            if os.path.exists(f):
                c = open(f).read().strip(); os.remove(f)
                if c: return c
            time.sleep(1)
        sys.exit('код так и не пришёл')
    return ask(hint + '\nКод: ')


def kc_context(page):
    """Keycloakify: страница рисуется JS-ом из объекта kcContext, форм в HTML нет."""
    import json, re
    if 'kcContext' not in page: return None
    def field(name):
        m = re.search(r'"%s":\s*"((?:[^"\\]|\\.)*)"' % name, page)
        return json.loads('"' + m.group(1) + '"') if m else None
    m = re.search(r'"message":\s*\{[^}]*?"summary":\s*"((?:[^"\\]|\\.)*)"[^}]*?\}', page, re.S)
    mt = re.search(r'"message":\s*\{[^}]*?"type":\s*"(\w+)"', page, re.S)
    def flag(name):
        m = re.search(r'"%s":\s*(true|false|\d+)' % name, page)
        return None if not m else (m.group(1) == 'true' if m.group(1) in ('true', 'false') else int(m.group(1)))
    return {'page': field('pageId') or '', 'action': field('loginAction'), 'url': field('url'), 'flag': flag,
            'phone': field('maskedPhone') or '',
            'msg': json.loads('"' + m.group(1) + '"') if m else '', 'msgtype': mt.group(1) if mt else '',
            'raw': page}


def login():
    jar = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    op.addheaders = [('User-Agent', UA), ('Accept-Language', 'ru,en;q=0.8')]
    user = os.environ.get('PULSE_LOGIN') or ask('Логин (почта @edu.mirea.ru): ')
    pwd = os.environ.get('PULSE_PASSWORD') or ask('Пароль (не отображается): ', secret=True)
    got = lambda: next((c.value for c in jar if c.name == 'Pulse.Auth.Cookie'), None)

    r = op.open(LOGIN_URL, timeout=30)
    url, page = r.geturl(), r.read().decode('utf-8', 'replace')
    sent_pwd = 0; sent_code = 0; restarts = 0; max_polls = 0; max_retries = 0
    for step in range(30):
        if got(): return got()
        k = kc_context(page)
        action, data = None, []
        if k and k['action']:
            pid = k['page'].lower(); msg = k['msg']
            if k['msgtype'] == 'error' and msg: print('SSO:', msg)
            if any(x in msg.lower() for x in ('начните снова', 'истек', 'истёк', 'timed out', 'expired')) and restarts < 2:
                # сессия входа живёт несколько минут: начинаем заново (придёт новый код)
                print('Сессия входа истекла, начинаю заново. Придёт новый код.')
                restarts += 1; sent_pwd = 0; sent_code = 0; max_polls = 0; max_retries = 0
                r = op.open(LOGIN_URL, timeout=30); url, page = r.geturl(), r.read().decode('utf-8', 'replace')
                continue
            if 'login-max-otp' in pid:
                # вход с кодом из МАКС: у страницы несколько состояний, см. AGENTS.md
                fl = k['flag']; action = k['action']
                if fl('deliveryPending'):
                    max_polls += 1
                    if max_polls > 40: sys.exit('МАКС так и не отправил код. Попробуйте позже.')
                    time.sleep(max(500, fl('deliveryPollAfterMillis') or 1500) / 1000)
                    data = [('deliveryPoll', 'true')]
                elif fl('sendFailed'):
                    max_retries += 1
                    if max_retries > 2: sys.exit('Не получилось отправить код в МАКС' + (f' ({msg})' if msg else '') + '.')
                    print('Код в МАКС не отправился, прошу ещё раз.')
                    data = [('retry', 'true')]
                elif fl('phoneNotRegistered') or fl('noPhoneNumber') or fl('isEnrollment'):
                    if not fl('showSkip'):
                        sys.exit('SSO просит привязать МАКС' + (f' ({msg})' if msg else '') + '. Войдите один раз через браузер на sso.mirea.ru и запустите снова.')
                    data = [('retry', ''), ('skip', 'true')]
                else:
                    if sent_code >= 3: sys.exit('Код трижды не подошёл.')
                    hint = 'Введите код, который пришёл в МАКС' + (f' на номер {k["phone"]}' if k['phone'] else '') + '. Он живёт несколько минут, вводите сразу.'
                    if k['msgtype'] == 'error' and msg: hint = msg + ' Введите код ещё раз.'
                    code = ''.join(ch for ch in code_from_user(hint) if ch.isdigit())[:6]
                    data = [('code', code), ('login', 'true')]
                    sent_code += 1
            elif 'max' in pid or 'max-account' in url or 'max-account-config' in k['raw'][:20000] and 'skip' in k['raw']:
                action, data = k['action'], [('skip', 'skip')]
            elif any(x in pid for x in ('code', 'otp', 'email')) or 'код' in msg.lower():
                if sent_code >= 3: sys.exit('Код трижды не подошёл.')
                hint = msg or 'SSO отправил код на вашу личную почту (из ЛКС). Сессия входа живёт несколько минут, вводите сразу.'
                if k['msgtype'] == 'error' and sent_code: hint = 'Код не подошёл. Введите новый.'
                field = 'otp' if 'otp' in pid else 'emailCode'
                action, data = k['action'], [(field, code_from_user(hint))]
                sent_code += 1
            elif 'login' in pid or 'username' in k['raw']:
                if sent_pwd: sys.exit('Логин или пароль не подошли' + (f' ({msg})' if msg else '') + '.')
                action, data = k['action'], [('username', user), ('password', pwd), ('rememberMe', 'on'), ('credentialId', '')]
                sent_pwd = 1
        if not action:
            p = parse(page)
            f_post = next((f for f in p.forms if f['action'].startswith('https://pulse.mirea.ru')), None)
            f_skip = next((f for f in p.forms if any(b[0] == 'skip' for b in f['buttons'])), None)
            f = f_post or f_skip
            if f:
                action = urllib.parse.urljoin(url, f['action'])
                data = [(n, v) for n, v, typ, _ in f['inputs'] if n] + ([('skip', 'skip')] if f is f_skip else [])
        if not action:
            dump = os.path.join(HERE, 'login-debug.html')
            open(dump, 'w', encoding='utf-8').write(page)
            sys.exit(f'Не понял страницу входа ({(k or {}).get("page") or url[:80]}). Сохранил её в login-debug.html'
                     ' (там нет пароля, но есть ваши данные из SSO — не выкладывайте).')
        r = op.open(urllib.request.Request(action, data=urllib.parse.urlencode(data).encode(), method='POST'), timeout=30)
        url, page = r.geturl(), r.read().decode('utf-8', 'replace')
    if got(): return got()
    sys.exit('Не удалось войти: Пульс не выдал куку.')


def cookie_alive(val):
    req = urllib.request.Request('https://pulse.mirea.ru/rtu_tc.rtu_attend.app.UserService/GetMeInfo', data=b'\0\0\0\0\0', method='POST',
                                 headers={'content-type': 'application/grpc-web+proto', 'x-grpc-web': '1', 'Cookie': 'Pulse.Auth.Cookie=' + val})
    try:
        raw = urllib.request.urlopen(req, timeout=20).read()
        # без входа Пульс всё равно отвечает 200, но вместо профиля (поле 1) кладёт ссылку на вход (поле 2)
        return len(raw) > 5 and not raw[0] & 0x80 and raw[5] == 0x0a
    except Exception:
        return False


def serve():
    os.chdir(SITE)
    class Q(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    for port in range(8000, 8100):
        try:
            srv = socketserver.TCPServer(('127.0.0.1', port), Q); break
        except OSError:
            continue
    url = f'http://127.0.0.1:{port}/'
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f'\nГотово! Открываю {url}\n(если браузер не открылся, скопируйте адрес; Ctrl+C — выйти)')
    webbrowser.open(url)
    try:
        while True: time.sleep(3600)
    except KeyboardInterrupt:
        print()


def main():
    print('Итоги года в универе · Пульс РТУ МИРЭА\n')
    val = open(COOKIE_FILE).read().strip().split('=', 1)[-1] if os.path.exists(COOKIE_FILE) else ''
    if val and cookie_alive(val):
        print('Вход сохранён с прошлого раза.')
    else:
        print('Вход через SSO МИРЭА (как на pulse.mirea.ru). Код придёт на личную почту из ЛКС.')
        val = login()
        fd = os.open(COOKIE_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as f: f.write(val)
        print('Вход выполнен.')
    extra = sys.argv[1:]
    if '--gender' not in extra and not os.environ.get('PULSE_GENDER'):
        g = ask('Тексты в мужском или женском роде? [м/ж, Enter = м]: ').lower()
        extra += ['--gender', 'f' if g.startswith(('ж', 'f')) else 'm']
    elif os.environ.get('PULSE_GENDER') and '--gender' not in extra:
        extra += ['--gender', os.environ['PULSE_GENDER']]
    print('\nСобираю данные (около минуты)…')
    rc = subprocess.call([sys.executable, os.path.join(HERE, 'gen.py'), '--cookie', COOKIE_FILE, '--out', SITE] + extra)
    if rc:
        sys.exit(rc)
    if os.environ.get('PULSE_NO_SERVE'):
        return
    serve()


if __name__ == '__main__':
    try:
        main()
    except SystemExit as e:
        if e.code not in (None, 0):
            print(e.code if isinstance(e.code, str) else f'ошибка (код {e.code})', file=sys.stderr)
            if os.name == 'nt': input('\nНажмите Enter, чтобы закрыть окно')
            sys.exit(1)
    except Exception as e:
        print('Что-то сломалось:', e, file=sys.stderr)
        if os.name == 'nt': input('\nНажмите Enter, чтобы закрыть окно')
        sys.exit(1)
